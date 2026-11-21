from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from psycopg import sql

from app.db import Database

Row = dict[str, Any]

WRITABLE_COLUMNS = frozenset(
    {"display_name", "dietary_preferences", "excluded_ingredients", "max_prep_minutes", "household_size"}
)


class ProfileRepository(Protocol):
    def get(self, user_id: UUID) -> Row | None: ...
    def update(self, user_id: UUID, changes: Row) -> Row | None: ...


class PgProfileRepository:
    def __init__(self, db: Database, user_id: UUID) -> None:
        self._db = db
        self._user_id = user_id

    def get(self, user_id: UUID) -> Row | None:
        with self._db.as_user(self._user_id) as cur:
            return cur.execute("select * from public.profiles where id = %s", (user_id,)).fetchone()

    def update(self, user_id: UUID, changes: Row) -> Row | None:
        unknown = set(changes) - WRITABLE_COLUMNS
        if unknown:
            raise ValueError(f"colonnes non autorisées : {sorted(unknown)}")
        cols = list(changes)
        query = sql.SQL("update public.profiles set {} where id = %s returning *").format(
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols)
        )
        with self._db.as_user(self._user_id) as cur:
            return cur.execute(query, [*(changes[c] for c in cols), user_id]).fetchone()
