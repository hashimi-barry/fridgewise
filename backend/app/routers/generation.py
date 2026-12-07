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
- 422 `empty_inventory` (/generate, /suggestion) : aucun aliment non périmé ; le LLM n'est pas
  appelé et rien n'est journalisé.

Journal (livrable 7) : chaque demande, réussie ou non, est écrite dans generation_runs /
generation_attempts (migration 0005) avec toutes ses tentatives ; `generation.log_id` donne
l'entrée. Lecture : GET /api/v1/generations et /api/v1/generations/{id}.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.deps import (
    CurrentUser,
    get_current_user,
    get_generation_log_repo,
    get_inventory_repo,
    get_profile_repo,
    get_recipe_repo,
)
from app.errors import AppError
from app.repositories.generation_log import GenerationLogRepository
from app.repositories.inventory import InventoryRepository
from app.repositories.profile import ProfileRepository
from app.repositories.recipes import RecipeRepository
from app.schemas.generation_api import (
    GenerateRequest,
    GenerateResponse,
    GenerationRun,
    GenerationRunSummary,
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


MAX_LOGGED_OUTPUT = 60_000  # même limite que le parsing (output_too_long) et que la colonne SQL
_CLIPPED = " […tronqué]"


def _clip(raw: str | None) -> str | None:
    """Une sortie trop longue (déjà rejetée par le parsing) est tronquée dans le journal."""
    if raw is None or len(raw) <= MAX_LOGGED_OUTPUT:
        return raw
    return raw[: MAX_LOGGED_OUTPUT - len(_CLIPPED)] + _CLIPPED


def _usages(llm: LLMClient | None) -> list[dict[str, Any]]:
    """Jetons et coût de chaque appel, dans l'ordre (client réel seulement ; [] en mode simulé).

    Le client est créé pour chaque requête : `usages` ne contient que les appels de cette génération.
    Un appel sans réponse (erreur réseau) n'a pas d'usage ; seul le dernier peut échouer, la boucle
    s'arrête alors : l'ordre suffit pour associer chaque usage à sa tentative.
    """
    rows = []
    for usage in getattr(llm, "usages", None) or []:
        cost = usage.cost_usd
        rows.append({"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                     "cost_usd": round(cost, 6) if cost is not None else None})
    return rows


class _Journal:
    """Écrit la demande et ses tentatives dans le journal (livrable 7).

    Au mieux : une panne du journal est consignée dans les logs du serveur, mais ne
    fait échouer ni la génération ni l'enregistrement de la recette.
    """

    def __init__(self, repo: GenerationLogRepository, ctx: GenerationContext, request: dict[str, Any],
                 llm: LLMClient | None = None) -> None:
        self._repo = repo
        self._mode = ctx.mode
        self._request = request
        self._llm = llm

    def write(self, result: GenerationResult, outcome: str, *, recipe_id: Any = None,
              final_errors: list[dict[str, Any]] | None = None) -> UUID | None:
        run = {"mode": self._mode, "request": self._request, "provider": result.provider,
               "prompt_version": result.prompt_version, "outcome": outcome,
               "recipe_id": recipe_id, "final_errors": final_errors or []}
        attempts = [{**a, "raw_output": _clip(a["raw_output"])} for a in result.attempts_as_dicts()]
        for attempt, usage in zip(attempts, _usages(self._llm), strict=False):
            attempt.update(usage)
        try:
            return self._repo.record(run, attempts)
        except Exception:
            logger.exception("Journal des générations : écriture impossible (outcome=%s)", outcome)
            return None


def _run(llm: LLMClient, ctx: GenerationContext, journal: _Journal) -> GenerationResult:
    # B6 : rien d'utilisable en stock -> inutile (et payant) d'appeler le LLM. Le plat ciblé, lui,
    # reste possible : tout y est « à acheter ».
    if ctx.mode != "target" and not any(lot.expiry_status != "expired" for lot in ctx.stock.values()):
        raise AppError(422, "empty_inventory",
                       "Aucun aliment utilisable : votre inventaire est vide ou tout y est périmé. "
                       "Ajoutez des aliments, puis réessayez.")
    try:
        result = generate_recipe(llm, ctx)
    except GenerationUnavailableError as exc:
        logger.warning("LLM indisponible (%s) après %d tentative(s)", llm.provider, len(exc.result.attempts))
        log_id = journal.write(exc.result, "llm_unavailable", final_errors=exc.result.last_errors)
        raise AppError(502, "llm_unavailable", "Le service de génération ne répond pas, réessayez plus tard",
                       {"generation": generation_info(exc.result, log_id)}) from None

    logger.info("Génération %s : %s en %d tentative(s) (provider=%s, prompt=%s)", ctx.mode,
                "acceptée" if result.ok else "rejetée", len(result.attempts),
                result.provider, result.prompt_version)
    if not result.ok:
        log_id = journal.write(result, "rejected", final_errors=result.last_errors)
        raise AppError(422, "generation_failed",
                       "Aucune recette valide n'a pu être générée avec votre inventaire",
                       {"errors": result.last_errors, "generation": generation_info(result, log_id)})
    return result


def _save(repo: RecipeRepository, body: RecipeCreate, result: GenerationResult, journal: _Journal) -> dict[str, Any]:
    """Même enregistrement que POST /recipes (revérification complète, une transaction)."""
    try:
        return repo.create(body.model_dump(exclude={"ingredients"}), [i.model_dump() for i in body.ingredients])
    except AppError as exc:
        details = exc.details if isinstance(exc.details, list) else [{"code": exc.code, "message": exc.message}]
        journal.write(result, "save_failed", final_errors=details)
        raise


@router.post("/generate", response_model=GenerateResponse, status_code=status.HTTP_201_CREATED)
def generate(
    body: GenerateRequest | None = None,
    user: CurrentUser = Depends(get_current_user),
    inventory: InventoryRepository = Depends(get_inventory_repo),
    profiles: ProfileRepository = Depends(get_profile_repo),
    recipes: RecipeRepository = Depends(get_recipe_repo),
    log: GenerationLogRepository = Depends(get_generation_log_repo),
    llm: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """Génère une recette avec ce qu'il y a dans l'inventaire et l'enregistre (statut `proposed`).

    Aucun ingrédient obligatoire ne peut manquer. Les aliments qui périment bientôt sont
    prioritaires ; exclusions, préférences et temps du profil sont respectés.
    Ensuite : `POST /recipes/{id}/consume` ou `/discard`, et éventuellement
    `POST /shopping-list/from-recipe/{id}` pour les ingrédients facultatifs manquants.
    Chaque appel est consigné dans le journal (`GET /generations`).
    """
    body = body or GenerateRequest()  # B8 : corps facultatif, comme /suggestion
    ctx = _context(inventory, profiles, user, mode="generate",
                   meal_type=body.meal_type, available_minutes=body.available_minutes)
    journal = _Journal(log, ctx, body.model_dump(mode="json", exclude_none=True), llm)
    result = _run(llm, ctx, journal)
    recipe = _save(recipes, result.recipe_create, result, journal)
    log_id = journal.write(result, "accepted", recipe_id=recipe["id"])
    return {"recipe": recipe, "meal_type": body.meal_type, "generation": generation_info(result, log_id)}


@router.post("/target", response_model=TargetResponse)
def target(
    body: TargetRequest,
    user: CurrentUser = Depends(get_current_user),
    inventory: InventoryRepository = Depends(get_inventory_repo),
    profiles: ProfileRepository = Depends(get_profile_repo),
    recipes: RecipeRepository = Depends(get_recipe_repo),
    log: GenerationLogRepository = Depends(get_generation_log_repo),
    llm: LLMClient = Depends(get_llm_client),
) -> dict[str, Any]:
    """L'utilisateur choisit un plat : qu'a-t-il déjà, que lui manque-t-il ?

    - `complete: true` : rien d'obligatoire ne manque, la recette est enregistrée (`recipe`).
    - `complete: false` : rien n'est enregistré ; `classification` et `shopping_list`
      sont à afficher. Les articles s'ajoutent un par un (`POST /shopping-list`).
    Chaque appel est consigné dans le journal (`GET /generations`).
    """
    ctx = _context(inventory, profiles, user, mode="target",
                   dish=body.dish, available_minutes=body.available_minutes)
    journal = _Journal(log, ctx, body.model_dump(mode="json", exclude_none=True), llm)
    result = _run(llm, ctx, journal)
    outcome = target_outcome(result.validation, ctx)
    recipe = None
    if outcome.complete and outcome.recipe_create:
        recipe = _save(recipes, outcome.recipe_create, result, journal)
    log_id = journal.write(result, "accepted", recipe_id=recipe["id"] if recipe else None)
    return {
        "complete": outcome.complete,
        "recipe": recipe,
        "classification": outcome.classification,
        "shopping_list": outcome.shopping_list,
        "generation": generation_info(result, log_id),
    }


# --- Journal des générations (livrable 7) — /api/v1/generations ----------------------
# Préfixe séparé : sous /recipes, « /recipes/generations » serait pris pour un id de recette.

log_router = APIRouter(prefix="/api/v1/generations", tags=["generation"])


@log_router.get("", response_model=list[GenerationRunSummary])
def list_generations(
    limit: int = Query(default=20, ge=1, le=100),
    log: GenerationLogRepository = Depends(get_generation_log_repo),
) -> list[dict[str, Any]]:
    """Demandes de génération de l'utilisateur, les plus récentes d'abord (sans les sorties brutes)."""
    return log.list(limit=limit)


@log_router.get("/{run_id}", response_model=GenerationRun)
def get_generation(run_id: UUID, log: GenerationLogRepository = Depends(get_generation_log_repo)) -> dict[str, Any]:
    """Une demande avec toutes ses tentatives : sortie brute du LLM, erreurs du validateur."""
    run = log.get(run_id)
    if run is None:
        raise AppError(404, "not_found", "Entrée du journal introuvable")
    return run
