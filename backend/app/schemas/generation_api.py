"""Entrées et sorties HTTP des routes de génération (membre 2).

Le format de sortie du LLM et les règles de validation sont dans
app/schemas/generation.py et app/services/generation/ (membre 4) ; ce fichier ne
décrit que ce que l'API reçoit du frontend et lui renvoie.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generation import MealType
from app.schemas.inventory import Quantity
from app.schemas.recipes import Recipe


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available_minutes: int | None = Field(
        default=None, ge=1, le=1440,
        description="Temps disponible maintenant ; la limite appliquée est min(ceci, temps max du profil)",
    )


class GenerateRequest(_Request):
    meal_type: MealType | None = Field(default=None, description="dejeuner (matin), diner (midi), souper, collation")


class TargetRequest(_Request):
    dish: str = Field(min_length=1, max_length=200, examples=["Pâtes à la crème"],
                      description="Plat voulu (texte de l'utilisateur, traité comme une donnée)")


class AttemptOut(BaseModel):
    attempt: int
    raw_output: str | None
    accepted: bool
    errors: list[dict[str, str]]


class GenerationInfo(BaseModel):
    """Trace de la génération : à afficher en démo et à journaliser (livrable 7)."""

    provider: str
    prompt_version: str
    attempts: list[AttemptOut]


class GenerateResponse(BaseModel):
    recipe: Recipe
    meal_type: MealType | None
    generation: GenerationInfo


class TargetLine(BaseModel):
    name: str
    quantity: Quantity | None
    unit: str | None
    inventory_item_id: UUID | None
    substitute: str | None


class Classification(BaseModel):
    available: list[TargetLine]
    missing_required: list[TargetLine]
    missing_optional: list[TargetLine]


class ShoppingNeed(BaseModel):
    name: str
    quantity: Quantity
    unit: str


class TargetResponse(BaseModel):
    complete: bool = Field(description="Aucun ingrédient obligatoire ne manque : la recette est enregistrée")
    recipe: Recipe | None = Field(description="Recette enregistrée si complete, sinon null")
    classification: Classification
    shopping_list: list[ShoppingNeed] = Field(
        description="Affichage seulement. Si complete : POST /shopping-list/from-recipe/{recipe.id} ; "
                    "sinon ajout article par article (POST /shopping-list)")
    generation: GenerationInfo


def generation_info(result: Any) -> dict[str, Any]:
    """GenerationResult (membre 4) -> GenerationInfo."""
    return {"provider": result.provider, "prompt_version": result.prompt_version,
            "attempts": result.attempts_as_dicts()}

