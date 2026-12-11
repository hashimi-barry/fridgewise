"""Modèles Pydantic des recettes (contrat JSON avec le membre 4 et le frontend)."""

from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.inventory import Quantity, _normalize_payload
from app.services.units import Unit

Step = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]

MAX_LLM_PAYLOAD_BYTES = 64_000


class RecipeStatus(StrEnum):
    proposed = "proposed"
    consumed = "consumed"
    discarded = "discarded"


class RecipeIngredientIn(BaseModel):
    """Un ingrédient. inventory_item_id = lot du stock utilisé ; null = ingrédient manquant."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120, examples=["Lait 2 %"])
    quantity: Quantity = Field(gt=0, examples=[250])
    unit: Unit = Field(examples=["ml"])
    inventory_item_id: UUID | None = None
    optional: bool = Field(default=False, description="true = facultatif, la recette se fait sans")
    substitute: str | None = Field(
        default=None, min_length=1, max_length=120, examples=["Persil séché"],
        description="Remplacement conseillé, en texte (pas de lot lié, pas garanti en stock)",
    )

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        return _normalize_payload(data)


class RecipeCreate(BaseModel):
    """Corps de POST /api/v1/recipes — une recette déjà validée par le service de génération."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=200, examples=["Omelette aux épinards"])
    servings: int | None = Field(default=None, ge=1, le=50)
    prep_minutes: int | None = Field(default=None, ge=1, le=1440)
    instructions: list[Step] = Field(min_length=1, max_length=50)
    ingredients: list[RecipeIngredientIn] = Field(min_length=1, max_length=50)
    justification: str | None = Field(
        default=None, min_length=1, max_length=1000, examples=["Les épinards périment demain"],
        description="« Pourquoi cette recette ? », écrite par le LLM",
    )
    llm_payload: dict[str, Any] | None = Field(
        default=None, description="Sortie brute du LLM, conservée pour la traçabilité (max. 64 Ko)"
    )

    @field_validator("llm_payload")
    @classmethod
    def _payload_size(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is not None and len(json.dumps(v, ensure_ascii=False).encode()) > MAX_LLM_PAYLOAD_BYTES:
            raise ValueError("llm_payload trop volumineux (max. 64 Ko)")
        return v


class RecipeIngredient(BaseModel):
    id: UUID
    position: int
    name: str
    quantity: Quantity
    unit: Unit
    inventory_item_id: UUID | None
    is_missing: bool
    lot_removed: bool = Field(
        default=False,
        description="Lié à un lot à la création, mais ce lot a été supprimé ou épuisé depuis : "
                    "la recette n'est plus consommable (can_consume false). is_missing est vrai aussi.",
    )
    # Quantité actuellement en stock dans le lot lié (null si manquant)
    available_quantity: Quantity | None
    optional: bool = Field(default=False, description="true = facultatif ; false = obligatoire")
    substitute: str | None = Field(default=None, description="Remplacement conseillé (texte)")


class Recipe(BaseModel):
    id: UUID
    title: str
    servings: int | None
    prep_minutes: int | None
    instructions: list[str]
    status: RecipeStatus
    created_at: datetime
    consumed_at: datetime | None
    justification: str | None = None
    rating: int | None = Field(default=None, description="Note de l'utilisateur, 1 à 5 ; null si pas notée")
    rated_at: datetime | None = None
    ingredients: list[RecipeIngredient]
    missing_count: int
    # true si POST /recipes/{id}/consume réussirait maintenant
    can_consume: bool


class RecipeSummary(BaseModel):
    id: UUID
    title: str
    status: RecipeStatus
    prep_minutes: int | None
    created_at: datetime
    consumed_at: datetime | None
    ingredient_count: int
    missing_count: int


class RecipeRating(BaseModel):
    """Corps de PUT /api/v1/recipes/{id}/rating. null efface la note."""

    model_config = ConfigDict(extra="forbid")

    rating: int | None = Field(ge=1, le=5, examples=[4])
