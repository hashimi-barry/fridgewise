"""Accès aux données de l'inventaire.

Le protocole InventoryRepository permet de remplacer PostgreSQL par un faux
dépôt en mémoire dans les tests (et par les autres membres pour développer
sans base de données).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol
from uuid import UUID

from psycopg import sql

from app.db import Database, adapt

Row = dict[str, Any]

# Colonnes modifiables par l'API (liste blanche : jamais de nom de colonne venant du client)
WRITABLE_COLUMNS = frozenset(
    {"name", "category", "quantity", "unit", "expiry_date", "expiry_is_estimated", "source"}
)


class InventoryRepository(Protocol):
    def list(self, *, expiring_before: date | None = None, category: str | None = None) -> list[Row]: ...
    def get(self, item_id: UUID) -> Row | None: ...
    def create(self, rows: list[Row]) -> list[Row]: ...
    def update(self, item_id: UUID, changes: Row) -> Row | None: ...
    def delete(self, item_id: UUID) -> bool: ...


def _columns(values: Row) -> list[str]:
    unknown = set(values) - WRITABLE_COLUMNS
    if unknown:
        raise ValueError(f"colonnes non autorisées : {sorted(unknown)}")
    return list(values)


class PgInventoryRepository:
    """Chaque méthode = une transaction au nom de l'utilisateur (RLS active).
    La condition user_id = auth.uid() est redondante avec la RLS : double sécurité."""

    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    def list(self, *, expiring_before: date | None = None, category: str | None = None) -> list[Row]:
        query = "select * from public.inventory_items where user_id = auth.uid()"
        params: list[Any] = []
        if expiring_before is not None:
            query += " and expiry_date <= %s"
            params.append(expiring_before)
        if category:
            query += " and category = %s"
            params.append(category)
        query += " order by expiry_date asc nulls last, name"
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query, params).fetchall()

    def get(self, item_id: UUID) -> Row | None:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(
                "select * from public.inventory_items where id = %s and user_id = auth.uid()", (item_id,)
            ).fetchone()

    def create(self, rows: list[Row]) -> list[Row]:
        # Une seule transaction : tous les aliments sont ajoutés, ou aucun
        created: list[Row] = []
        with self._db.as_user(self._user_id) as cur:
            for row in rows:
                values = adapt(row)
                cols = _columns(values)
                query = sql.SQL("insert into public.inventory_items ({}) values ({}) returning *").format(
                    sql.SQL(", ").join(map(sql.Identifier, cols)),
                    sql.SQL(", ").join(sql.Placeholder() * len(cols)),
                )
                created.append(cur.execute(query, [values[c] for c in cols]).fetchone())
        return created

    def update(self, item_id: UUID, changes: Row) -> Row | None:
        values = adapt(changes)
        cols = _columns(values)
        query = sql.SQL(
            "update public.inventory_items set {} where id = %s and user_id = auth.uid() returning *"
        ).format(sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols))
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query, [*(values[c] for c in cols), item_id]).fetchone()

    def delete(self, item_id: UUID) -> bool:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(
                "delete from public.inventory_items where id = %s and user_id = auth.uid() returning id",
                (item_id,),
            ).fetchone() is not None
