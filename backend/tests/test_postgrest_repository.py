"""Vérifie les requêtes HTTP réellement envoyées à PostgREST (sans réseau)."""

import uuid
from datetime import date

import httpx
from postgrest import SyncPostgrestClient
from postgrest.constants import DEFAULT_POSTGREST_CLIENT_HEADERS

from app.repositories.inventory import PostgrestInventoryRepository
from app.repositories.stock import PostgrestStockRepository


def _db(handler):
    return SyncPostgrestClient(
        "https://test-project.supabase.co/rest/v1",
        headers={**DEFAULT_POSTGREST_CLIENT_HEADERS, "apikey": "k", "Authorization": "Bearer user-jwt"},
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_list_query():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=[])

    PostgrestInventoryRepository(_db(handler)).list(expiring_before=date(2026, 12, 1), category="Légumes")
    req = seen[0]
    assert req.method == "GET" and req.url.path == "/rest/v1/inventory_items"
    assert req.url.params["expiry_date"] == "lte.2026-12-01"
    assert req.url.params["category"] == "eq.Légumes"
    assert req.url.params["order"] == "expiry_date.asc"
    assert req.headers["authorization"] == "Bearer user-jwt"  # jeton de l'utilisateur => RLS


def test_insert_uses_column_defaults():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(201, json=[{"id": "x"}])

    PostgrestInventoryRepository(_db(handler)).create([{"name": "Lait", "quantity": 1000.0, "unit": "ml"}])
    assert seen[0].method == "POST"
    assert "missing=default" in seen[0].headers["prefer"]  # user_id = auth.uid() par défaut
    assert "return=representation" in seen[0].headers["prefer"]


def test_consume_calls_rpc():
    seen = []
    rid = uuid.uuid4()

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"recipe_id": str(rid), "consumed": []})

    out = PostgrestStockRepository(_db(handler)).consume_recipe(rid)
    assert seen[0].url.path == "/rest/v1/rpc/consume_recipe"
    assert out["recipe_id"] == str(rid)
