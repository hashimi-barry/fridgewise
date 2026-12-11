"""Boucle de génération : 1 appel au LLM + au plus 2 régénérations.

À chaque tentative : sortie brute -> parsing -> validateur. Une sortie rejetée est
renvoyée au LLM avec la liste des erreurs. Après la dernière tentative rejetée, le
résultat est un échec (le routeur répond 422 `generation_failed`).

Aucun accès à la base : le résultat contient la recette validée (RecipeCreate) et la
liste de toutes les tentatives, que le backend (membre 2) enregistre et journalise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.recipes import RecipeCreate
from app.services.generation.parsing import parse_llm_output
from app.services.generation.prompts import PROMPT_VERSION, build_messages, retry_messages
from app.services.generation.validator import GenerationContext, Problem, ValidationResult, validate_recipe
from app.services.llm.client import LLMClient, LLMUnavailableError

MAX_RETRIES = 2  # régénérations après le premier appel


@dataclass
class Attempt:
    attempt: int                 # 1, 2, 3
    raw_output: str | None       # réponse brute du LLM (None s'il n'a pas répondu)
    accepted: bool
    errors: list[Problem]        # raisons du rejet, au format {field, code, message}

    def as_dict(self) -> dict[str, Any]:
        return {"attempt": self.attempt, "raw_output": self.raw_output,
                "accepted": self.accepted, "errors": self.errors}


@dataclass
class GenerationResult:
    provider: str
    prompt_version: str
    attempts: list[Attempt] = field(default_factory=list)
    validation: ValidationResult | None = None  # celle de la tentative acceptée

    @property
    def ok(self) -> bool:
        return bool(self.attempts) and self.attempts[-1].accepted

    @property
    def recipe_create(self) -> RecipeCreate | None:
        """Corps de POST /recipes ; None si échec, ou si /target est incomplet."""
        return self.validation.recipe_create if self.ok and self.validation else None

    @property
    def last_errors(self) -> list[Problem]:
        return self.attempts[-1].errors if self.attempts else []

    def attempts_as_dicts(self) -> list[dict[str, Any]]:
        return [a.as_dict() for a in self.attempts]


class GenerationUnavailableError(LLMUnavailableError):
    """Le LLM n'a pas répondu ; porte les tentatives déjà faites (à journaliser aussi)."""

    def __init__(self, message: str, result: GenerationResult) -> None:
        super().__init__(message)
        self.result = result


def generate_recipe(llm: LLMClient, ctx: GenerationContext, *, max_retries: int = MAX_RETRIES) -> GenerationResult:
    result = GenerationResult(provider=llm.provider, prompt_version=PROMPT_VERSION)
    messages = build_messages(ctx)

    for number in range(1, max_retries + 2):
        try:
            raw = llm.complete(messages)
        except LLMUnavailableError as exc:
            result.attempts.append(Attempt(number, None, False, [
                {"field": "recette", "code": "llm_unavailable", "message": str(exc) or "LLM indisponible"}]))
            raise GenerationUnavailableError(str(exc) or "LLM indisponible", result) from exc

        parsed = parse_llm_output(raw)
        if parsed.recipe is None:
            errors = parsed.errors
        else:
            validation = validate_recipe(parsed.recipe, ctx, parsed.payload)
            errors = validation.errors
            if not errors:
                result.attempts.append(Attempt(number, raw, True, []))
                result.validation = validation
                return result

        result.attempts.append(Attempt(number, raw, False, errors))
        messages = messages + retry_messages(raw, errors)

    return result
