from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from postgrest import SyncPostgrestClient

Row = dict[str, Any]


class ProfileRepository(Protocol):
    def get(self, user_id: UUID) -> Row | None: ...
    def update(self, user_id: UUID, changes: Row) -> Row | None: ...


class PostgrestProfileRepository:
    TABLE = "profiles"

    def __init__(self, db: SyncPostgrestClient) -> None:
        self._db = db

    def get(self, user_id: UUID) -> Row | None:
        rows = self._db.from_(self.TABLE).select("*").eq("id", str(user_id)).limit(1).execute().data
        return rows[0] if rows else None

    def update(self, user_id: UUID, changes: Row) -> Row | None:
        rows = self._db.from_(self.TABLE).update(changes).eq("id", str(user_id)).execute().data
        return rows[0] if rows else None
