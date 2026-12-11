"""Recettes (contrat, section 4, et ``docs/generation-contrat-frontend.md``, section 2).

Justification écrite par le LLM, ingrédients facultatifs avec substitut, lot disparu
depuis la création (``lot_removed``) et note de l'utilisateur (1 à 5).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from fridgewise_ui.contracts.common import RecipeStatus, RequestModel, ResponseModel, Unit

MIN_RATING, MAX_RATING = 1, 5


class RecipeIngredient(ResponseModel):
    id: str
    position: int
    name: str
    quantity: float
    unit: Unit
    inventory_item_id: str | None
    is_missing: bool
    lot_removed: bool = False
    available_quantity: float | None
    optional: bool = False
    substitute: str | None = None


class Recipe(ResponseModel):
    id: str
    title: str
    servings: int | None
    prep_minutes: int | None
    instructions: list[str]
    status: RecipeStatus
    created_at: datetime
    consumed_at: datetime | None
    justification: str | None = None
    rating: int | None = None
    rated_at: datetime | None = None
    ingredients: list[RecipeIngredient]
    missing_count: int
    can_consume: bool


class RecipeSummary(ResponseModel):
    id: str
    title: str
    status: RecipeStatus
    prep_minutes: int | None
    created_at: datetime
    consumed_at: datetime | None
    ingredient_count: int
    missing_count: int


class RecipeRating(RequestModel):
    """Corps de ``PUT /recipes/{id}/rating`` ; ``None`` efface la note."""

    rating: int | None = Field(ge=MIN_RATING, le=MAX_RATING)
