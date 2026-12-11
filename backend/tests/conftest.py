"""Fixtures : l'API tourne sans base de données, avec des dépôts en mémoire.

Ces faux dépôts servent aussi aux autres membres pour développer sans PostgreSQL.
Les tests contre une vraie base sont dans tests/integration/.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime
from typing import Any

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")
os.environ.setdefault("JWT_SECRET", "unit-test-secret-not-for-production-0123456789")

import pytest
from fastapi.testclient import TestClient

from app.deps import CurrentUser, get_current_user, get_inventory_repo, get_profile_repo, get_stock_repo
from app.main import create_app

USER_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


class NoDatabase:
    """Remplace la base dans les tests unitaires : toute utilisation est une erreur."""

    def as_user(self, *_):
        raise AssertionError("les tests unitaires ne doivent pas toucher la base")

    as_api = as_user


class FakeInventoryRepository:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def list(self, *, expiring_before: date | None = None, category: str | None = None) -> list[dict]:
        rows = list(self.rows.values())
        if expiring_before is not None:
            rows = [r for r in rows if r["expiry_date"] and r["expiry_date"] <= expiring_before]
        if category:
            rows = [r for r in rows if r["category"] == category]
        return sorted(rows, key=lambda r: (r["expiry_date"] is None, r["expiry_date"] or date.min))

    def get(self, item_id: uuid.UUID) -> dict | None:
        return self.rows.get(str(item_id))

    def create(self, rows: list[dict]) -> list[dict]:
        now = datetime.now(UTC).isoformat()
        created = []
        for row in rows:
            rid = str(uuid.uuid4())
            full = {"id": rid, "user_id": str(USER_ID), "created_at": now, "updated_at": now, **row}
            self.rows[rid] = full
            created.append(full)
        return created

    def update(self, item_id: uuid.UUID, changes: dict) -> dict | None:
        row = self.rows.get(str(item_id))
        if row is None:
            return None
        row.update(changes, updated_at=datetime.now(UTC).isoformat())
        return row

    def delete(self, item_id: uuid.UUID) -> bool:
        return self.rows.pop(str(item_id), None) is not None


class FakeProfileRepository:
    def __init__(self) -> None:
        now = datetime.now(UTC).isoformat()
        self.row = {
            "id": str(USER_ID), "display_name": "Test", "dietary_preferences": [],
            "excluded_ingredients": [], "max_prep_minutes": None, "household_size": 1,
            "created_at": now, "updated_at": now,
        }

    def get(self, user_id: uuid.UUID) -> dict | None:
        return self.row if str(user_id) == self.row["id"] else None

    def update(self, user_id: uuid.UUID, changes: dict) -> dict | None:
        if str(user_id) != self.row["id"]:
            return None
        self.row.update(changes)
        return self.row


class FakeStockRepository:
    def __init__(self) -> None:
        self.result: Any = None
        self.error: Exception | None = None

    def consume_recipe(self, recipe_id: uuid.UUID) -> dict:
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def inventory_repo() -> FakeInventoryRepository:
    return FakeInventoryRepository()


@pytest.fixture
def profile_repo() -> FakeProfileRepository:
    return FakeProfileRepository()


@pytest.fixture
def stock_repo() -> FakeStockRepository:
    return FakeStockRepository()


@pytest.fixture
def client(inventory_repo, profile_repo, stock_repo):
    app = create_app(database=NoDatabase())
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(USER_ID, "test@x.dev")
    app.dependency_overrides[get_inventory_repo] = lambda: inventory_repo
    app.dependency_overrides[get_profile_repo] = lambda: profile_repo
    app.dependency_overrides[get_stock_repo] = lambda: stock_repo
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def anon_client():
    """Client SANS surcharge d'authentification."""
    with TestClient(create_app(database=NoDatabase()), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(autouse=True)
def _settings_isolated_from_dotenv(monkeypatch):
    """Les tests ne lisent jamais backend/.env.

    Ce fichier peut contenir LLM_PROVIDER=real et une vraie clé (essais à la main) : sans cette
    isolation, des tests qui comptent sur les valeurs par défaut échouaient, et d'autres risquaient
    d'appeler la vraie API (coût). Les variables d'environnement posées par un test restent prises
    en compte ; seules celles de la machine et du fichier .env sont écartées.
    """
    from app.config import Settings, get_settings
    from app.services.llm.settings import LLMSettings, get_llm_settings

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setitem(LLMSettings.model_config, "env_file", None)
    for name in ("LLM_PROVIDER", "VISION_PROVIDER", "LLM_MODEL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    get_llm_settings.cache_clear()
    yield
    get_settings.cache_clear()
    get_llm_settings.cache_clear()
