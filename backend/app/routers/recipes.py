"""Enregistrement et consultation des recettes — /api/v1/recipes (membre 2, pour le membre 4).

Cycle de vie : proposed --(POST /consume)--> consumed
                       \\--(POST /discard)--> discarded
Note de 1 à 5 : PUT /rating, sur une recette proposée ou consommée.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.deps import get_recipe_repo
from app.errors import AppError
from app.repositories.recipes import RecipeRepository
from app.schemas.recipes import Recipe, RecipeCreate, RecipeRating, RecipeStatus, RecipeSummary

router = APIRouter(prefix="/api/v1/recipes", tags=["recipes"])


def _not_found() -> AppError:
    return AppError(404, "not_found", "Recette introuvable")


@router.post("", response_model=Recipe, status_code=status.HTTP_201_CREATED)
def create_recipe(body: RecipeCreate, repo: RecipeRepository = Depends(get_recipe_repo)) -> dict:
    """Enregistre une recette proposée par le service de génération.

    Le backend vérifie, dans une seule transaction, avant d'écrire quoi que ce soit :
    lots appartenant à l'utilisateur, même unité que le stock, stock suffisant,
    aucun ingrédient exclu par le profil. Sinon : 422 `invalid_recipe`, avec la
    liste des problèmes dans `details`.
    """
    recipe = body.model_dump(exclude={"ingredients"})
    ingredients = [i.model_dump() for i in body.ingredients]
    return repo.create(recipe, ingredients)


@router.get("", response_model=list[RecipeSummary])
def list_recipes(
    status_filter: RecipeStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    repo: RecipeRepository = Depends(get_recipe_repo),
) -> list[dict]:
    """Recettes de l'utilisateur, les plus récentes d'abord."""
    return repo.list(status=status_filter.value if status_filter else None, limit=limit)


@router.get("/{recipe_id}", response_model=Recipe)
def get_recipe(recipe_id: UUID, repo: RecipeRepository = Depends(get_recipe_repo)) -> dict:
    """Détail d'une recette, avec le stock actuel de chaque ingrédient et `can_consume`."""
    recipe = repo.get(recipe_id)
    if recipe is None:
        raise _not_found()
    return recipe


@router.post("/{recipe_id}/discard", response_model=Recipe)
def discard_recipe(recipe_id: UUID, repo: RecipeRepository = Depends(get_recipe_repo)) -> dict:
    """L'utilisateur refuse la proposition. Le stock n'est pas touché."""
    recipe = repo.discard(recipe_id)
    if recipe is None:
        raise _not_found()
    return recipe


@router.put("/{recipe_id}/rating", response_model=Recipe)
def rate_recipe(recipe_id: UUID, body: RecipeRating, repo: RecipeRepository = Depends(get_recipe_repo)) -> dict:
    """Note de l'utilisateur, de 1 à 5 ; `{"rating": null}` efface la note.

    Une nouvelle note remplace l'ancienne. 409 `conflict` si la recette a été rejetée.
    """
    recipe = repo.rate(recipe_id, body.rating)
    if recipe is None:
        raise _not_found()
    return recipe
