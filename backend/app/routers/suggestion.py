"""Suggestion selon l'heure — POST /api/v1/recipes/suggestion (membre 4).

Comme /generate, mais le type de repas n'est pas demandé : il est déduit de l'heure
locale (app/services/generation/suggestion.py, plages à valider par l'équipe).

Ce routeur ne réécrit rien : lecture de l'inventaire et du profil, génération, erreurs,
enregistrement et journal (livrable 7) sont ceux de app/routers/generation.py (membre 2),
importés tels quels. Chaque suggestion est journalisée avec `mode = 'suggestion'`.

POST et non GET : la route enregistre une recette (statut `proposed`) et appelle le LLM ;
elle n'est ni sûre ni idempotente, deux appels donnent deux recettes.

À inclure dans main.py (membre 2) : `app.include_router(suggestion.router)`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, status

from app.deps import (
    CurrentUser,
    get_current_user,
    get_generation_log_repo,
    get_inventory_repo,
    get_profile_repo,
    get_recipe_repo,
)
from app.repositories.generation_log import GenerationLogRepository
from app.repositories.inventory import InventoryRepository
from app.repositories.profile import ProfileRepository
from app.repositories.recipes import RecipeRepository
from app.routers.generation import _context, _Journal, _run, _save
from app.schemas.generation_api import GenerateResponse, _Request, generation_info
from app.services.generation.suggestion import current_meal_type, local_now
from app.services.llm.client import LLMClient
from app.services.llm.factory import get_llm_client

router = APIRouter(prefix="/api/v1/recipes", tags=["generation"])


class SuggestionRequest(_Request):
    """Seul `available_minutes` (facultatif) : le type de repas vient de l'heure."""


@router.post("/suggestion", response_model=GenerateResponse, status_code=status.HTTP_201_CREATED)
def suggestion(
    body: SuggestionRequest | None = None,
    user: CurrentUser = Depends(get_current_user),
    inventory: InventoryRepository = Depends(get_inventory_repo),
    profiles: ProfileRepository = Depends(get_profile_repo),
    recipes: RecipeRepository = Depends(get_recipe_repo),
    log: GenerationLogRepository = Depends(get_generation_log_repo),
    llm: LLMClient = Depends(get_llm_client),
    now: datetime = Depends(local_now),
) -> dict[str, Any]:
    """Propose le repas du moment (déjeuner, dîner, souper ou collation selon l'heure locale)
    avec l'inventaire, et l'enregistre (statut `proposed`).

    Mêmes règles et mêmes erreurs que `/generate` ; `meal_type` de la réponse = type choisi.
    Ensuite : `POST /recipes/{id}/consume` ou `/discard`.
    Chaque appel est consigné dans le journal (`GET /generations`), avec `mode = 'suggestion'`
    et le type de repas choisi dans `request`.
    """
    body = body or SuggestionRequest()
    meal = current_meal_type(now)  # heure lue dans le fuseau app_timezone
    ctx = _context(inventory, profiles, user, mode="suggestion",
                   meal_type=meal, available_minutes=body.available_minutes)
    # Demande journalisée : ce que le frontend a envoyé, plus le type de repas déduit de l'heure
    request = {**body.model_dump(mode="json", exclude_none=True), "meal_type": meal.value}
    journal = _Journal(log, ctx, request, llm)
    result = _run(llm, ctx, journal)
    recipe = _save(recipes, result.recipe_create, result, journal)
    log_id = journal.write(result, "accepted", recipe_id=recipe["id"])
    return {"recipe": recipe, "meal_type": meal, "generation": generation_info(result, log_id)}
