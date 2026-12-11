"""Génération de recettes : ``/recipes/generate``, ``/recipes/target`` et ``/recipes/suggestion``.

Calqué sur ``backend/app/schemas/generation_api.py`` (membres 2 et 4). Chaque
appel réussi enregistre une recette côté backend : le frontend n'appelle donc ces
routes qu'à la demande explicite de l'utilisateur, jamais en boucle.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator

from fridgewise_ui.contracts.common import RequestModel, ResponseModel
from fridgewise_ui.contracts.recipes import Recipe

MealType = Literal["dejeuner", "diner", "souper", "collation"]
MEAL_TYPES: tuple[str, ...] = MealType.__args__  # type: ignore[attr-defined]

MAX_DISH_LENGTH = 200


class _GenerationRequest(RequestModel):
    available_minutes: int | None = Field(default=None, ge=1, le=1440)


class GenerateRequest(_GenerationRequest):
    meal_type: MealType | None = None


class SuggestionRequest(_GenerationRequest):
    """Corps de ``POST /recipes/suggestion`` : le type de repas est déduit de l'heure."""


class TargetRequest(_GenerationRequest):
    dish: str = Field(min_length=1, max_length=MAX_DISH_LENGTH)

    @field_validator("dish")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        # str_strip_whitespace retire déjà les espaces : une saisie vide est refusée
        # avant l'appel (le backend accepte encore « "   " », bogue B4).
        if not value:
            raise ValueError("Indiquez le plat souhaité.")
        return value


class AttemptOut(ResponseModel):
    attempt: int
    raw_output: str | None
    accepted: bool
    errors: list[dict[str, Any]]


class GenerationInfo(ResponseModel):
    """Trace d'une génération : fournisseur, version du prompt, tentatives."""

    provider: str
    prompt_version: str
    attempts: list[AttemptOut]
    log_id: str | None = None


class GenerateResponse(ResponseModel):
    recipe: Recipe
    meal_type: MealType | None
    generation: GenerationInfo


class TargetLine(ResponseModel):
    name: str
    quantity: float | None
    unit: str | None
    inventory_item_id: str | None
    substitute: str | None


class Classification(ResponseModel):
    available: list[TargetLine]
    missing_required: list[TargetLine]
    missing_optional: list[TargetLine]


class ShoppingNeed(ResponseModel):
    name: str
    quantity: float
    unit: str


class TargetResponse(ResponseModel):
    complete: bool
    recipe: Recipe | None
    classification: Classification
    shopping_list: list[ShoppingNeed]
    generation: GenerationInfo
