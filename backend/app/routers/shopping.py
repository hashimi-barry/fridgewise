"""Liste d'épicerie — /api/v1/shopping-list (membre 2, avec le membre 4)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.deps import get_shopping_repo
from app.errors import AppError
from app.repositories.shopping import ShoppingRepository
from app.schemas.inventory import InventoryItem
from app.schemas.shopping import (
    FromRecipeResult,
    PurchaseRequest,
    ShoppingItem,
    ShoppingItemCreate,
    ShoppingItemUpdate,
)

router = APIRouter(prefix="/api/v1/shopping-list", tags=["shopping-list"])


def _not_found() -> AppError:
    return AppError(404, "not_found", "Article introuvable dans la liste d'épicerie")


@router.get("", response_model=list[ShoppingItem])
def list_items(
    include_checked: bool = Query(default=True, description="false = seulement ce qu'il reste à acheter"),
    repo: ShoppingRepository = Depends(get_shopping_repo),
) -> list[dict]:
    """Articles à acheter d'abord, puis les articles cochés."""
    return repo.list(include_checked=include_checked)


@router.post("", response_model=ShoppingItem, status_code=status.HTTP_201_CREATED)
def add_item(body: ShoppingItemCreate, repo: ShoppingRepository = Depends(get_shopping_repo)) -> dict:
    """Ajout manuel. Si le même article (même nom, même unité) est déjà à acheter,
    sa quantité augmente au lieu de créer un doublon."""
    return repo.add(body.name, body.quantity, body.unit)


@router.post("/from-recipe/{recipe_id}", response_model=FromRecipeResult, status_code=status.HTTP_201_CREATED)
def add_from_recipe(recipe_id: UUID, repo: ShoppingRepository = Depends(get_shopping_repo)) -> dict:
    """Ajoute ce qui manque pour préparer la recette, calculé avec le stock actuel :
    ingrédients absents + manque des ingrédients dont le stock est insuffisant.
    Une seule fois par recette (409 `already_added` ensuite)."""
    return repo.add_from_recipe(recipe_id)


@router.delete("/checked", status_code=status.HTTP_204_NO_CONTENT)
def clear_checked(repo: ShoppingRepository = Depends(get_shopping_repo)) -> Response:
    """Supprime tous les articles cochés."""
    repo.clear_checked()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{item_id}", response_model=ShoppingItem)
def update_item(item_id: UUID, body: ShoppingItemUpdate,
                repo: ShoppingRepository = Depends(get_shopping_repo)) -> dict:
    """Cocher/décocher, renommer, changer la quantité. 409 si le résultat crée un doublon."""
    item = repo.update(item_id, body.changes())
    if item is None:
        raise _not_found()
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: UUID, repo: ShoppingRepository = Depends(get_shopping_repo)) -> Response:
    if not repo.delete(item_id):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{item_id}/purchase", response_model=InventoryItem, status_code=status.HTTP_201_CREATED)
def purchase_item(item_id: UUID, body: PurchaseRequest | None = None,
                  repo: ShoppingRepository = Depends(get_shopping_repo)) -> dict:
    """Article acheté : il devient un aliment de l'inventaire et quitte la liste.
    Le corps est optionnel (quantité réelle, date de péremption, catégorie)."""
    overrides = body.model_dump(exclude_unset=True) if body else {}
    return repo.purchase(item_id, overrides)
