"""Sortie brute du LLM -> LLMRecipe, ou liste d'erreurs (jamais d'exception)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.schemas.generation import LLMRecipe

Problem = dict[str, str]

MAX_RAW_CHARS = 60_000  # bien en dessous des 64 Ko acceptés pour llm_payload

# ```json ... ``` (les LLM entourent souvent le JSON d'un bloc Markdown)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)


@dataclass
class ParseResult:
    recipe: LLMRecipe | None
    payload: dict[str, Any] | None  # JSON décodé, conservé tel quel pour llm_payload
    errors: list[Problem] = field(default_factory=list)


def _problem(field_: str, code: str, message: str) -> Problem:
    return {"field": field_, "code": code, "message": message}


def _field_path(loc: tuple[Any, ...]) -> str:
    return ".".join(str(p) for p in loc) or "recette"


def parse_llm_output(raw: str | None) -> ParseResult:
    if raw is None or not raw.strip():
        return ParseResult(None, None, [_problem("recette", "empty_output", "Réponse vide : un objet JSON est attendu")])
    if len(raw) > MAX_RAW_CHARS:
        return ParseResult(None, None, [_problem("recette", "output_too_long",
                                                 f"Réponse trop longue ({len(raw)} caractères, max. {MAX_RAW_CHARS})")])

    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return ParseResult(None, None, [_problem("recette", "invalid_json",
                                                 f"JSON invalide (ligne {exc.lineno}, colonne {exc.colno}) : {exc.msg}. "
                                                 "Répondre uniquement avec un objet JSON, sans texte autour")])
    if not isinstance(data, dict):
        return ParseResult(None, None, [_problem("recette", "invalid_json", "Un objet JSON {…} est attendu")])

    try:
        recipe = LLMRecipe.model_validate(data)
    except ValidationError as exc:
        errors = [_problem(_field_path(e["loc"]), "invalid_format", e["msg"]) for e in exc.errors()]
        return ParseResult(None, data, errors)
    return ParseResult(recipe, data, [])
