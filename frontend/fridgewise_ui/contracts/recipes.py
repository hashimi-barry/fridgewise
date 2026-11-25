"""Recettes (contrat, section 4).

Écarts en discussion avec l'équipe (non encore dans le contrat) : justification
de la recette, ingrédients facultatifs avec substitut, note de 1 à 5. Ils
seront ajoutés ici quand le contrat sera mis à jour.
"""

from __future__ import annotations

from datetime import datetime

from fridgewise_ui.contracts.common import RecipeStatus, ResponseModel, Unit


class RecipeIngredient(ResponseModel):
    id: str
    position: int
    name: str
    quantity: float
    unit: Unit
    inventory_item_id: str | None
    is_missing: bool
    available_quantity: float | None


class Recipe(ResponseModel):
    id: str
    title: str
    servings: int | None
    prep_minutes: int | None
    instructions: list[str]
    status: RecipeStatus
    created_at: datetime
    consumed_at: datetime | None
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
