"""Consommation d'une recette — partagé entre membre 2 (stock) et membre 4 (recettes).

Le membre 4 crée la recette et ses ingrédients (avec inventory_item_id pour ceux
qui viennent du stock). Cet endpoint décrémente le stock en une seule transaction.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.deps import get_stock_repo
from app.repositories.stock import StockRepository
from app.schemas.inventory import ConsumeResult

router = APIRouter(prefix="/api/v1/recipes", tags=["stock"])


@router.post("/{recipe_id}/consume", response_model=ConsumeResult)
def consume_recipe(recipe_id: UUID, repo: StockRepository = Depends(get_stock_repo)) -> dict:
    """Confirme la préparation : tout est décrémenté, ou rien (409 / 422 sinon)."""
    return repo.consume_recipe(recipe_id)
