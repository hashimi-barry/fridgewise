"""Accès PostgreSQL : pool de connexions et transactions « au nom de l'utilisateur »."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from enum import Enum
from typing import Any
from uuid import UUID

from psycopg import Cursor
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool


def create_pool(database_url: str, max_size: int = 10) -> ConnectionPool:
    pool = ConnectionPool(
        database_url,
        min_size=1,
        max_size=max_size,
        kwargs={"row_factory": dict_row},
        check=ConnectionPool.check_connection,
        open=False,
        name="fridgewise",
    )
    # Échoue tout de suite, avec un message clair, si la base est injoignable
    pool.open(wait=True, timeout=10)
    return pool


def adapt(values: dict[str, Any]) -> dict[str, Any]:
    """Enums Python -> leur valeur texte (castée vers les types enum PostgreSQL)."""
    return {k: (v.value if isinstance(v, Enum) else v) for k, v in values.items()}


class Database:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    @contextmanager
    def as_user(self, user_id: UUID) -> Iterator[Cursor[DictRow]]:
        """Transaction où PostgreSQL « est » l'utilisateur : la RLS s'applique.

        SET LOCAL / set_config(..., true) sont annulés à la fin de la transaction,
        donc une connexion rendue au pool ne garde jamais l'identité précédente.
        Commit si le bloc se termine normalement, rollback sinon.
        """
        with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("set local role authenticated")
            cur.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(user_id),))
            yield cur

    @contextmanager
    def as_api(self) -> Iterator[Cursor[DictRow]]:
        """Transaction avec le rôle de l'API : uniquement pour auth.users / auth.refresh_tokens."""
        with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            yield cur
