"""Accès aux données de l'inventaire.

Le protocole InventoryRepository permet de remplacer Supabase par un faux
dépôt en mémoire dans les tests (et par les autres membres pour développer
sans réseau).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol
from uuid import UUID

from postgrest import SyncPostgrestClient

Row = dict[str, Any]


class InventoryRepository(Protocol):
    def list(self, *, expiring_before: date | None = None, category: str | None = None) -> list[Row]: ...
    def get(self, item_id: UUID) -> Row | None: ...
    def create(self, rows: list[Row]) -> list[Row]: ...
    def update(self, item_id: UUID, changes: Row) -> Row | None: ...
    def delete(self, item_id: UUID) -> bool: ...


class PostgrestInventoryRepository:
    """Implémentation Supabase. Le client porte le jeton de l'utilisateur : la RLS filtre."""

    TABLE = "inventory_items"

    def __init__(self, db: SyncPostgrestClient) -> None:
        self._db = db

    def list(self, *, expiring_before: date | None = None, category: str | None = None) -> list[Row]:
        query = self._db.from_(self.TABLE).select("*")
        if expiring_before is not None:
            query = query.lte("expiry_date", expiring_before.isoformat())
        if category:
            query = query.eq("category", category)
        # ASC => NULLS LAST par défaut dans PostgreSQL : les produits sans date en dernier
        return query.order("expiry_date").execute().data

    def get(self, item_id: UUID) -> Row | None:
        rows = self._db.from_(self.TABLE).select("*").eq("id", str(item_id)).limit(1).execute().data
        return rows[0] if rows else None

    def create(self, rows: list[Row]) -> list[Row]:
        return self._db.from_(self.TABLE).insert(rows, default_to_null=False).execute().data

    def update(self, item_id: UUID, changes: Row) -> Row | None:
        rows = self._db.from_(self.TABLE).update(changes).eq("id", str(item_id)).execute().data
        return rows[0] if rows else None

    def delete(self, item_id: UUID) -> bool:
        rows = self._db.from_(self.TABLE).delete().eq("id", str(item_id)).execute().data
        return bool(rows)
