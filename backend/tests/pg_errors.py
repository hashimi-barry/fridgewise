"""Fabrique d'erreurs psycopg avec un SQLSTATE choisi (pour les tests unitaires)."""

from types import SimpleNamespace

import psycopg


def pg_error(sqlstate: str, message: str) -> psycopg.Error:
    cls = type("FakePgError", (psycopg.DatabaseError,), {
        "sqlstate": sqlstate,
        "diag": property(lambda self: SimpleNamespace(message_primary=message)),
    })
    return cls(message)
