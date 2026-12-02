"""Entrées et sorties HTTP des routes de génération (membre 2).

Le format de sortie du LLM et les règles de validation sont dans
app/schemas/generation.py et app/services/generation/ (membre 4) ; ce fichier ne
décrit que ce que l'API reçoit du frontend et lui renvoie.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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
    # B4 : espaces retirés avant le contrôle de longueur, « "   " » est refusé (422 validation_error)
    dish: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] = Field(
        examples=["Pâtes à la crème"], description="Plat voulu (texte de l'utilisateur, traité comme une donnée)")


class AttemptOut(BaseModel):
    attempt: int
    raw_output: str | None
    accepted: bool
    errors: list[dict[str, str]]


class GenerationInfo(BaseModel):
    """Trace de la génération, à afficher en démo. Enregistrée dans le journal (livrable 7)."""

    provider: str
    prompt_version: str
    attempts: list[AttemptOut]
    log_id: UUID | None = Field(
        default=None, description="Entrée du journal (GET /generations/{id}) ; null si l'écriture du journal a échoué")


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


def generation_info(result: Any, log_id: UUID | None = None) -> dict[str, Any]:
    """GenerationResult (membre 4) -> GenerationInfo."""
    return {"provider": result.provider, "prompt_version": result.prompt_version,
            "attempts": result.attempts_as_dicts(), "log_id": str(log_id) if log_id else None}


# --- Journal des générations (GET /generations) --------------------------------

GenerationMode = Literal["generate", "suggestion", "target"]
GenerationOutcome = Literal["accepted", "rejected", "llm_unavailable", "save_failed"]


class GenerationRunSummary(BaseModel):
    id: UUID
    mode: GenerationMode
    request: dict[str, Any] = Field(description="Paramètres de la demande : meal_type, available_minutes, dish")
    provider: str
    prompt_version: str
    outcome: GenerationOutcome = Field(
        description="accepted, rejected (aucune tentative valide), llm_unavailable, "
                    "save_failed (recette valide refusée à l'enregistrement)")
    recipe_id: UUID | None
    final_errors: list[dict[str, Any]] = Field(description="Erreurs qui ont arrêté la demande (vide si acceptée)")
    attempt_count: int
    cost_usd: float | None = Field(
        default=None, description="Coût estimé de toutes les tentatives, en dollars US ; null en mode simulé")
    created_at: datetime


class LoggedAttempt(AttemptOut):
    input_tokens: int | None = None
    output_tokens: int | None = Field(default=None, description="Raisonnement compris")
    cost_usd: float | None = Field(default=None, description="Estimation d'après le tarif public du modèle")


class GenerationRun(GenerationRunSummary):
    attempts: list[LoggedAttempt]

