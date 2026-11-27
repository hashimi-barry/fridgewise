"""Route POST /recipes/suggestion : LLM simulé, dépôts en mémoire, heure fixée (aucune base).

Le routeur n'est pas encore inclus dans main.py : il est monté ici sur l'application de test.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.deps import get_recipe_repo
from app.routers import suggestion
from app.services.generation.suggestion import local_now
from app.services.llm.client import LLMUnavailableError
from app.services.llm.factory import get_llm_client
from app.services.llm.fake import FakeLLMClient
from tests.test_generation_api import FakeRecipeRepository, recipe_json, use

SUGGESTION = "/api/v1/recipes/suggestion"
TORONTO = ZoneInfo("America/Toronto")


def at(hour: int, minute: int = 0, tz=TORONTO) -> datetime:
    return datetime(2026, 11, 27, hour, minute, tzinfo=tz)


@pytest.fixture
def recipe_repo(inventory_repo):
    return FakeRecipeRepository(inventory_repo)


@pytest.fixture
def llm():
    return {"client": FakeLLMClient([])}


@pytest.fixture
def clock():
    return {"now": at(18)}


@pytest.fixture
def api(client, recipe_repo, llm, clock):
    app = client.app
    if not any(getattr(r, "path", None) == SUGGESTION for r in app.routes):  # pas encore dans main.py
        app.include_router(suggestion.router)
    app.dependency_overrides[get_recipe_repo] = lambda: recipe_repo
    app.dependency_overrides[get_llm_client] = lambda: llm["client"]
    app.dependency_overrides[local_now] = lambda: clock["now"]
    return client


@pytest.fixture
def stock(inventory_repo):
    rows = inventory_repo.create([
        {"name": "Épinards", "category": "legumes", "quantity": 200, "unit": "g",
         "expiry_date": date.today() + timedelta(days=1), "expiry_is_estimated": False, "source": "manual"},
        {"name": "Oeufs", "category": "oeufs", "quantity": 6, "unit": "unit",
         "expiry_date": date.today() + timedelta(days=10), "expiry_is_estimated": False, "source": "manual"},
    ])
    return {r["name"]: r["id"] for r in rows}


@pytest.mark.parametrize(("now", "meal"), [
    (at(8), "dejeuner"), (at(12, 30), "diner"), (at(18), "souper"), (at(15, 30), "collation"), (at(23), "collation"),
])
def test_meal_type_follows_the_clock(api, llm, stock, clock, recipe_repo, now, meal):
    clock["now"] = now
    client = use(llm, recipe_json(stock, meal=meal))
    resp = api.post(SUGGESTION)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["meal_type"] == meal
    assert body["recipe"]["status"] == "proposed"
    assert f'"type_repas": "{meal}"' in client.calls[0][-1]["content"]
    assert '"mode": "suggestion"' in client.calls[0][-1]["content"]
    assert len(recipe_repo.created) == 1


def test_clock_is_read_in_app_timezone(api, llm, stock, clock):
    clock["now"] = datetime(2026, 11, 27, 13, 0, tzinfo=UTC)  # 8 h à Toronto
    use(llm, recipe_json(stock, meal="dejeuner"))
    assert api.post(SUGGESTION).json()["meal_type"] == "dejeuner"


def test_empty_body_and_available_minutes(api, llm, stock, clock):
    use(llm, recipe_json(stock), recipe_json(stock))
    assert api.post(SUGGESTION, json={}).status_code == 201
    client = use(llm, recipe_json(stock))
    assert api.post(SUGGESTION, json={"available_minutes": 20}).status_code == 201
    assert '"temps_max_minutes": 20' in client.calls[0][-1]["content"]


@pytest.mark.parametrize("payload", [{"meal_type": "souper"}, {"available_minutes": 0}, {"dish": "Pâtes"}])
def test_invalid_body(api, payload):
    resp = api.post(SUGGESTION, json=payload)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_wrong_meal_type_is_regenerated(api, llm, stock, clock):
    clock["now"] = at(8)
    use(llm, recipe_json(stock, meal="souper"), recipe_json(stock, meal="dejeuner"))
    attempts = api.post(SUGGESTION).json()["generation"]["attempts"]
    assert [a["accepted"] for a in attempts] == [False, True]
    assert attempts[0]["errors"][0]["code"] == "wrong_meal_type"


def test_generation_failed_saves_nothing(api, llm, stock, recipe_repo):
    use(llm, *[recipe_json(stock, meal="dejeuner")] * 3)  # 18 h : souper attendu
    resp = api.post(SUGGESTION)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "generation_failed"
    assert recipe_repo.created == []


def test_llm_unavailable(api, llm, stock, recipe_repo):
    use(llm, LLMUnavailableError("panne"))
    resp = api.post(SUGGESTION)
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "llm_unavailable"
    assert recipe_repo.created == []


def test_stock_changed_during_generation(api, llm, stock, inventory_repo, recipe_repo):
    use(llm, recipe_json(stock))  # 4 oeufs, validés contre un stock de 6
    original = recipe_repo.create

    def create_after_change(recipe, ingredients):
        inventory_repo.rows[str(stock["Oeufs"])]["quantity"] = 1  # consommés entre-temps
        return original(recipe, ingredients)

    recipe_repo.create = create_after_change
    resp = api.post(SUGGESTION)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "invalid_recipe"
    assert recipe_repo.created == []


def test_get_creates_nothing(api, llm, recipe_repo):
    # GET tombe sur GET /recipes/{recipe_id} : « suggestion » n'est pas un UUID -> 422, sans génération
    resp = api.get(SUGGESTION)
    assert resp.status_code == 422
    assert llm["client"].calls == [] and recipe_repo.created == []


def test_requires_authentication(anon_client):
    anon_client.app.include_router(suggestion.router)
    assert anon_client.post(SUGGESTION).status_code == 401


def test_unknown_item_id_is_rejected(api, llm, stock, recipe_repo):
    invented = recipe_json(stock, {"item_id": str(uuid.uuid4()), "nom": "Truffe", "quantite": 10,
                                   "unite": "g", "statut": "disponible"}, meal="souper")
    use(llm, invented, recipe_json(stock, meal="souper"))
    resp = api.post(SUGGESTION)
    assert resp.status_code == 201
    assert resp.json()["generation"]["attempts"][0]["errors"][0]["code"] == "item_not_found"
