"""Opérations de stock transactionnelles (fonctions SQL appelées par RPC)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from postgrest import SyncPostgrestClient


class StockRepository(Protocol):
    def consume_recipe(self, recipe_id: UUID) -> dict[str, Any]: ...


class PostgrestStockRepository:
    def __init__(self, db: SyncPostgrestClient) -> None:
        self._db = db

    def consume_recipe(self, recipe_id: UUID) -> dict[str, Any]:
        # Toute la consommation se fait dans UNE transaction côté PostgreSQL
        # (voir public.consume_recipe dans database/migrations/0001_init.sql).
        return self._db.rpc("consume_recipe", {"p_recipe_id": str(recipe_id)}).execute().data
