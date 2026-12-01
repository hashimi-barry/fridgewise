"""Endpoints de l'inventaire — /api/v1/inventory (membre 2)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.deps import get_inventory_repo
from app.errors import AppError
from app.repositories.inventory import InventoryRepository
from app.schemas.inventory import (
    InventoryBatchCreate,
    InventoryItem,
    InventoryItemCreate,
    InventoryItemUpdate,
)
from app.services.categories import normalize_category
from app.services.dates import today
from app.services.shelf_life import with_estimated_expiry

router = APIRouter(prefix="/api/v1/inventory", tags=["inventory"])

def _not_found() -> AppError:
    return AppError(404, "not_found", "Aliment introuvable dans l'inventaire")


@router.get("", response_model=list[InventoryItem])
def list_items(
    expiring_within_days: int | None = Query(
        default=None, ge=0, le=365,
        description="Ne garder que les aliments qui périment d'ici N jours (périmés inclus)",
    ),
    category: str | None = Query(default=None, max_length=60, description="Valeur ou libellé de catégorie"),
    repo: InventoryRepository = Depends(get_inventory_repo),
) -> list[dict]:
    """Inventaire de l'utilisateur, trié par date de péremption (sans date en dernier)."""
    before = today() + timedelta(days=expiring_within_days) if expiring_within_days is not None else None
    try:
        cat = normalize_category(category).value if category else None
    except ValueError as exc:
        raise AppError(422, "validation_error", "Données invalides",
                       [{"field": "category", "message": str(exc)}]) from None
    return repo.list(expiring_before=before, category=cat)


@router.get("/{item_id}", response_model=InventoryItem)
def get_item(item_id: UUID, repo: InventoryRepository = Depends(get_inventory_repo)) -> dict:
    item = repo.get(item_id)
    if item is None:
        raise _not_found()
    return item


@router.post("", response_model=InventoryItem, status_code=status.HTTP_201_CREATED)
def create_item(body: InventoryItemCreate, repo: InventoryRepository = Depends(get_inventory_repo)) -> dict:
    return repo.create([body.row()])[0]


@router.post("/batch", response_model=list[InventoryItem], status_code=status.HTTP_201_CREATED)
def create_items(body: InventoryBatchCreate, repo: InventoryRepository = Depends(get_inventory_repo)) -> list[dict]:
    """Ajout groupé (une seule requête SQL, tout ou rien) — utilisé après confirmation
    des produits extraits d'une photo.

    Un produit sans date reçoit une date estimée selon sa catégorie, marquée
    `expiry_is_estimated: true` (voir app/services/shelf_life.py). Sans estimation
    possible (« boissons », « autre »), la date reste vide.
    """
    return repo.create([with_estimated_expiry(item.row()) for item in body.items])


@router.patch("/{item_id}", response_model=InventoryItem)
def update_item(
    item_id: UUID,
    body: InventoryItemUpdate,
    repo: InventoryRepository = Depends(get_inventory_repo),
) -> dict:
    item = repo.update(item_id, body.changes())
    if item is None:
        raise _not_found()
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: UUID, repo: InventoryRepository = Depends(get_inventory_repo)) -> Response:
    if not repo.delete(item_id):
        raise _not_found()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
