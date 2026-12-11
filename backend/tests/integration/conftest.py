"""Tests de bout en bout : vraie base PostgreSQL, vraies migrations, vraie RLS.

Lancement (base Docker démarrée) :
    FRIDGEWISE_TEST_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest tests/integration
Une base temporaire « fridgewise_test » est créée puis supprimée. Sans la variable,
ces tests sont ignorés.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

from app.db import Database, create_pool
from app.main import create_app

ADMIN_URL = os.environ.get("FRIDGEWISE_TEST_ADMIN_URL")
MIGRATIONS = sorted((Path(__file__).parents[3] / "database" / "migrations").glob("*.sql"))
TEST_DB = "fridgewise_test"
API_PASSWORD = "integration-test-api-password"

def _url(**changes: str) -> str:
    return make_conninfo(**{**conninfo_to_dict(ADMIN_URL), **changes})


@pytest.fixture(scope="session")
def database():
    # Un `pytestmark` défini dans un conftest.py n'a aucun effet : le skip doit être ici.
    # Tous les tests d'intégration passent par cette fixture (directement ou via api / admin).
    if not ADMIN_URL:
        pytest.skip("FRIDGEWISE_TEST_ADMIN_URL non défini : tests d'intégration ignorés")
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        role_before = _api_role_state(admin)
        admin.execute(f"drop database if exists {TEST_DB} with (force)")
        admin.execute(f"create database {TEST_DB}")
    try:
        with psycopg.connect(_url(dbname=TEST_DB), autocommit=True) as conn:
            for migration in MIGRATIONS:
                conn.execute(migration.read_text(encoding="utf-8"))
            conn.execute(psycopg.sql.SQL("alter role fridgewise_api login password {}").format(API_PASSWORD))
            conn.execute(f"grant connect on database {TEST_DB} to fridgewise_api")
        pool = create_pool(_url(dbname=TEST_DB, user="fridgewise_api", password=API_PASSWORD))
        try:
            yield Database(pool)
        finally:
            pool.close()
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
            admin.execute(f"drop database if exists {TEST_DB} with (force)")
            _restore_api_role(admin, role_before)


def _api_role_state(admin) -> tuple[bool, str | None] | None:
    """Connexion et mot de passe (chiffré) de fridgewise_api avant les tests ; None si le rôle n'existe pas.

    Un rôle PostgreSQL vaut pour tout le serveur, pas pour une base : sans cette sauvegarde, lancer
    les tests sur la base Docker de développement changeait le mot de passe de l'API locale.
    """
    row = admin.execute("select rolcanlogin, rolpassword from pg_authid where rolname = 'fridgewise_api'").fetchone()
    return (row[0], row[1]) if row else None


def _restore_api_role(admin, state: tuple[bool, str | None] | None) -> None:
    """Remet fridgewise_api comme avant les tests (un mot de passe déjà chiffré est gardé tel quel)."""
    can_login, password = state if state is not None else (False, None)  # créé par 0000 : nologin
    admin.execute(psycopg.sql.SQL("alter role fridgewise_api {} password {}").format(
        psycopg.sql.SQL("login" if can_login else "nologin"),
        psycopg.sql.Literal(password) if password is not None else psycopg.sql.SQL("null"),
    ))


@pytest.fixture(scope="session")
def api(database):
    with TestClient(create_app(database=database), raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def admin(database):
    """Connexion superutilisateur à la base de test (contourne la RLS) pour préparer des données."""
    with psycopg.connect(_url(dbname=TEST_DB), autocommit=True, row_factory=dict_row) as conn:
        yield conn


@pytest.fixture
def new_user(api):
    """Crée un compte et renvoie (user_id, en-têtes d'authentification, session)."""
    def make(display_name: str | None = None):
        email = f"user-{uuid.uuid4().hex[:10]}@test.dev"
        resp = api.post("/api/v1/auth/signup", json={"email": email, "password": "motdepasse123",
                                                     "display_name": display_name})
        assert resp.status_code == 201, resp.text
        session = resp.json()["session"]
        return session["user"]["id"], {"Authorization": f"Bearer {session['access_token']}"}, session | {"email": email}
    return make
