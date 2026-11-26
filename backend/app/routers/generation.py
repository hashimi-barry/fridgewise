"""Génération de recettes par le LLM — /api/v1/recipes/generate et /target (membre 2).

Ce routeur ne fait que brancher le module du membre 4 (app/services/generation/) sur
l'API : il lit l'inventaire et le profil (lecture seule), lance la boucle de
génération, puis enregistre la recette acceptée avec le même dépôt que POST /recipes,
qui revérifie tout dans une transaction (le stock a pu changer entre-temps).

« Le LLM propose, le logiciel vérifie et décide. »

Erreurs propres à ces routes (format commun, voir app/errors.py) :
- 422 `generation_failed` : aucune des 3 tentatives n'a passé le validateur ;
  `details.errors` = erreurs de la dernière tentative, `details.generation` = toutes.
- 502 `llm_unavailable` : le LLM n'a pas répondu ; `details.generation` = tentatives faites.
- 422 `invalid_recipe` : recette acceptée mais refusée à l'enregistrement (stock modifié
  pendant la génération) ; rien n'est enregistré.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, status

from app.deps import (
    CurrentUser,
    get_current_user,
    get_inventory_repo,
    get_profile_repo,
    get_recipe_repo,
)
from app.errors import AppError
from app.repositories.inventory import InventoryRepository
from app.repositories.profile import ProfileRepository
from app.repositories.recipes import RecipeRepository
from app.schemas.generation_api import (
    GenerateRequest,
    GenerateResponse,
    TargetRequest,
    TargetResponse,
    generation_info,
)
from app.schemas.inventory import InventoryItem
from app.schemas.recipes import RecipeCreate
from app.services.generation.loop import GenerationResult, GenerationUnavailableError, generate_recipe
from app.services.generation.target import target_outcome
from app.services.generation.validator import GenerationContext, Mode
from app.services.llm.client import LLMClient
from app.services.llm.factory import get_llm_client

logger = logging.getLogger("fridgewise.generation")

router = APIRouter(prefix="/api/v1/recipes", tags=["generation"])


def _context(
    inventory: InventoryRepository,
    profiles: ProfileRepository,
    user: CurrentUser,
    *,
    mode: Mode,
    **kwargs: Any,
) -> GenerationContext:
    # InventoryItem ajoute les champs calculés (days_until_expiry, expiry_status) utilisés
    # par le prompt ; repo.list() trie déjà par péremption, l'ordre est conservé.
    rows = [InventoryItem.model_validate(row).model_dump() for row in inventory.list()]
    return GenerationContext.build(rows, profiles.get(user.id), mode=mode, **kwargs)


def _run(llm: LLMClient, ctx: GenerationContext) -> GenerationResult:
    try:
        result = generate_recipe(llm, ctx)
    except GenerationUnavailableError as exc:
        logger.warning("LLM indisponible (%s) après %d tentative(s)", llm.provider, len(exc.result.attempts))
        raise AppError(502, "llm_unavailable", "Le service de génération ne répond pas, réessayez plus tard",
                       {"generation": generation_info(exc.result)}) from None

    logger.info("Génération %s : %s en %d tentative(s) (provider=%s, prompt=%s)", ctx.mode,
                "acceptée" if result.ok else "rejetée", len(result.attempts),
                result.provider, result.prompt_version)
    if not result.ok:
        raise AppError(422, "generation_failed",
                       "Aucune recette valide n'a pu être générée avec votre inventaire",
                       {"errors": result.last_errors, "generation": generation_info(result)})
    return result


def _save(repo: RecipeRepository, body: RecipeCreate) -> dict[str, Any]:
    """Même enregistrement que POST /recipes (revérification complète, une transaction)."""
    return repo.create(body.model_dump(exclude={"ingredients"}), [i.model_dump() for i in body.ingredients])


@router.post("/generate", response_model=GenerateResponse, status_code=status.HTTP_201_CREATED)
def generate(
    body: GenerateRequest,
    user: CurrentUser = Depends(get_current_user),
    inventory: InventoryRepository = Depends(get_inventory_repo),
    profiles: ProfileRepository = Depends(get_profile_repo),
    recipes: RecipeRepository = Depends(get_recipe_repo),
    llm: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """Génère une recette avec ce qu'il y a dans l'inventaire et l'enregistre (statut `proposed`).

    Aucun ingrédient obligatoire ne peut manquer. Les aliments qui périment bientôt sont
    prioritaires ; exclusions, préférences et temps du profil sont respectés.
    Ensuite : `POST /recipes/{id}/consume` ou `/discard`, et éventuellement
    `POST /shopping-list/from-recipe/{id}` pour les ingrédients facultatifs manquants.
    """
    ctx = _context(inventory, profiles, user, mode="generate",
                   meal_type=body.meal_type, available_minutes=body.available_minutes)
    result = _run(llm, ctx)
    recipe = _save(recipes, result.recipe_create)
    return {"recipe": recipe, "meal_type": body.meal_type, "generation": generation_info(result)}


@router.post("/target", response_model=TargetResponse)
def target(
    body: TargetRequest,
    user: CurrentUser = Depends(get_current_user),
    inventory: InventoryRepository = Depends(get_inventory_repo),
    profiles: ProfileRepository = Depends(get_profile_repo),
    recipes: RecipeRepository = Depends(get_recipe_repo),
    llm: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """L'utilisateur choisit un plat : qu'a-t-il déjà, que lui manque-t-il ?

    - `complete: true` : rien d'obligatoire ne manque, la recette est enregistrée (`recipe`).
    - `complete: false` : rien n'est enregistré ; `classification` et `shopping_list`
      sont à afficher. Les articles s'ajoutent un par un (`POST /shopping-list`).
    """
    ctx = _context(inventory, profiles, user, mode="target",
                   dish=body.dish, available_minutes=body.available_minutes)
    result = _run(llm, ctx)
    outcome = target_outcome(result.validation, ctx)
    recipe = _save(recipes, outcome.recipe_create) if outcome.complete and outcome.recipe_create else None
    return {
        "complete": outcome.complete,
        "recipe": recipe,
        "classification": outcome.classification,
        "shopping_list": outcome.shopping_list,
        "generation": generation_info(result),
    }
