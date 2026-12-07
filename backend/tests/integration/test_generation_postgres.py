"""Génération + journal (livrable 7) sur PostgreSQL : vraies routes, vraie RLS.

Le LLM est celui de développement (LLM_PROVIDER=fake par défaut), ou un FakeLLMClient
quand le test a besoin de réponses précises.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager

import psycopg
import pytest

from app.services.llm.factory import get_llm_client
from app.services.llm.fake import FakeLLMClient

from tests.integration.conftest import API_PASSWORD, TEST_DB, _url


def _stock(api, headers, name, quantity, unit):
    resp = api.post("/api/v1/inventory", headers=headers, json={"name": name, "quantity": quantity, "unit": unit})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


@contextmanager
def _llm(api, *responses):
    api.app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient(list(responses))
    try:
        yield
    finally:
        api.app.dependency_overrides.pop(get_llm_client, None)


@contextmanager
def _as_user(user_id):
    """Connexion du rôle de l'API passée en « authenticated » pour cet utilisateur (comme l'API)."""
    with psycopg.connect(_url(dbname=TEST_DB, user="fridgewise_api", password=API_PASSWORD)) as conn:
        conn.execute("set role authenticated")
        conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(user_id),))
        yield conn


def test_generate_writes_journal(api, admin, new_user):
    _, alice, _ = new_user()
    _stock(api, alice, "Épinards", 200, "g")
    _stock(api, alice, "Oeufs", 6, "unit")

    resp = api.post("/api/v1/recipes/generate", headers=alice, json={"meal_type": "souper"})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    log_id = body["generation"]["log_id"]
    assert log_id is not None

    run = admin.execute("select * from public.generation_runs where id = %s", (log_id,)).fetchone()
    assert run["outcome"] == "accepted" and run["mode"] == "generate"
    assert str(run["recipe_id"]) == body["recipe"]["id"]
    assert run["request"] == {"meal_type": "souper"}
    attempts = admin.execute("select * from public.generation_attempts where run_id = %s", (log_id,)).fetchall()
    assert [a["accepted"] for a in attempts] == [True] and attempts[0]["raw_output"]

    listed = api.get("/api/v1/generations", headers=alice).json()
    assert [r["id"] for r in listed] == [log_id] and listed[0]["attempt_count"] == 1
    detail = api.get(f"/api/v1/generations/{log_id}", headers=alice).json()
    assert detail["attempts"][0]["raw_output"] == attempts[0]["raw_output"]


def test_rejected_generation_is_journaled(api, admin, new_user):
    _, alice, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    with _llm(api, "pas du json", "toujours pas", "non"):
        resp = api.post("/api/v1/recipes/generate", headers=alice, json={})
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "generation_failed"
    log_id = resp.json()["error"]["details"]["generation"]["log_id"]

    run = admin.execute("select outcome, recipe_id, final_errors from public.generation_runs where id = %s",
                        (log_id,)).fetchone()
    assert run["outcome"] == "rejected" and run["recipe_id"] is None
    assert run["final_errors"][0]["code"] == "invalid_json"
    outputs = admin.execute("select raw_output from public.generation_attempts where run_id = %s order by attempt",
                            (log_id,)).fetchall()
    assert [o["raw_output"] for o in outputs] == ["pas du json", "toujours pas", "non"]


def test_journal_isolation(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    log_id = api.post("/api/v1/recipes/generate", headers=alice, json={}).json()["generation"]["log_id"]

    assert api.get("/api/v1/generations", headers=bob).json() == []
    assert api.get(f"/api/v1/generations/{log_id}", headers=bob).status_code == 404


def test_journal_is_append_only(api, new_user):
    alice_id, alice, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    log_id = api.post("/api/v1/recipes/generate", headers=alice, json={}).json()["generation"]["log_id"]

    with _as_user(alice_id) as conn:
        for sql in ("update public.generation_runs set outcome = 'rejected' where id = %s",
                    "delete from public.generation_runs where id = %s",
                    "delete from public.generation_attempts where run_id = %s"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(sql, (log_id,))
            conn.rollback()
            conn.execute("set role authenticated")
            conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(alice_id),))


def test_journal_cannot_point_to_someone_elses_data(api, new_user):
    _, alice, _ = new_user()
    bob_id, _, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    body = api.post("/api/v1/recipes/generate", headers=alice, json={}).json()
    alice_recipe, alice_run = body["recipe"]["id"], body["generation"]["log_id"]

    with _as_user(bob_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # recette d'Alice
            conn.execute("insert into public.generation_runs (mode, provider, prompt_version, outcome, recipe_id) "
                         "values ('generate', 'fake', 'v1', 'accepted', %s)", (alice_recipe,))
        conn.rollback()
        conn.execute("set role authenticated")
        conn.execute("select set_config('request.jwt.claim.sub', %s, false)", (str(bob_id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # demande d'Alice
            conn.execute("insert into public.generation_attempts (run_id, attempt, accepted) values (%s, 9, false)",
                         (alice_run,))


def test_deleting_recipe_keeps_journal(api, admin, new_user):
    _, alice, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    body = api.post("/api/v1/recipes/generate", headers=alice, json={}).json()
    admin.execute("delete from public.recipes where id = %s", (body["recipe"]["id"],))
    run = admin.execute("select recipe_id, outcome from public.generation_runs where id = %s",
                        (body["generation"]["log_id"],)).fetchone()
    assert run == {"recipe_id": None, "outcome": "accepted"}


def test_unknown_run_is_404(api, new_user):
    _, alice, _ = new_user()
    assert api.get(f"/api/v1/generations/{uuid.uuid4()}", headers=alice).status_code == 404


def test_tokens_and_cost_are_journaled(api, admin, new_user):
    from app.services.llm.real import Usage

    _, alice, _ = new_user()
    _stock(api, alice, "Oeufs", 6, "unit")
    client = FakeLLMClient(["pas du json", "toujours pas", "non"])
    client.usages = [Usage("claude-haiku-5-5", 2000, 400)] * 3  # comme le vrai client après 3 appels
    api.app.dependency_overrides[get_llm_client] = lambda: client
    try:
        resp = api.post("/api/v1/recipes/generate", headers=alice, json={})
    finally:
        api.app.dependency_overrides.pop(get_llm_client, None)
    assert resp.status_code == 422
    log_id = resp.json()["error"]["details"]["generation"]["log_id"]

    detail = api.get(f"/api/v1/generations/{log_id}", headers=alice).json()
    assert [(a["input_tokens"], a["output_tokens"], a["cost_usd"]) for a in detail["attempts"]] == [
        (2000, 400, 0.0004)] * 3
    assert detail["cost_usd"] == pytest.approx(0.0012)
    listed = api.get("/api/v1/generations", headers=alice).json()
    assert listed[0]["cost_usd"] == pytest.approx(0.0012)
    # Mode simulé : pas de jetons ni de coût
    plain = api.post("/api/v1/recipes/generate", headers=alice, json={}).json()["generation"]["log_id"]
    plain_detail = api.get(f"/api/v1/generations/{plain}", headers=alice).json()
    assert plain_detail["cost_usd"] is None and plain_detail["attempts"][0]["input_tokens"] is None


def test_empty_inventory_and_no_body(api, admin, new_user):
    """B6 : 422 empty_inventory sans journal ; B8 : /generate sans corps."""
    _, alice, _ = new_user()
    for url in ("/api/v1/recipes/generate", "/api/v1/recipes/suggestion"):
        resp = api.post(url, headers=alice)
        assert resp.status_code == 422 and resp.json()["error"]["code"] == "empty_inventory", resp.text
    assert api.get("/api/v1/generations", headers=alice).json() == []

    _stock(api, alice, "Oeufs", 6, "unit")
    assert api.post("/api/v1/recipes/generate", headers=alice).status_code == 201
