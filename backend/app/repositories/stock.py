"""Opérations de stock transactionnelles (fonctions SQL)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from app.db import Database


class StockRepository(Protocol):
    def consume_recipe(self, recipe_id: UUID) -> dict[str, Any]: ...


class PgStockRepository:
    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    def consume_recipe(self, recipe_id: UUID) -> dict[str, Any]:
        # Toute la consommation se fait dans UNE transaction côté PostgreSQL
        # (voir public.consume_recipe dans database/migrations/0001_init.sql).
        with self._db.as_user(self._user_id) as cur:
            return cur.execute("select public.consume_recipe(%s) as result", (recipe_id,)).fetchone()["result"]
