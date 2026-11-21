import uuid

import httpx
import pytest
from postgrest import APIError

from app.config import get_settings
from app.errors import AppError
from app.services.supabase_auth import SupabaseAuthClient

RECIPE = "aaaaaaaa-0000-0000-0000-000000000001"


# --- Consommation --------------------------------------------------------------

def test_consume_ok(client, stock_repo):
    item_id = str(uuid.uuid4())
    stock_repo.result = {"recipe_id": RECIPE, "consumed": [
        {"item_id": item_id, "name": "Lait", "quantity": 300.0, "unit": "ml", "remaining": 700.0}]}
    resp = client.post(f"/api/v1/recipes/{RECIPE}/consume")
    assert resp.status_code == 200
    assert resp.json()["consumed"][0]["remaining"] == 700.0


@pytest.mark.parametrize(("pg_code", "status"), [("PT409", 409), ("PT422", 422), ("PT404", 404)])
def test_consume_errors_from_sql_function(client, stock_repo, pg_code, status):
    msg = "Ingrédient « Oeufs » : stock insuffisant (4.00 unit disponibles, 10.00 unit requis)"
    stock_repo.error = APIError({"code": pg_code, "message": msg})
    resp = client.post(f"/api/v1/recipes/{RECIPE}/consume")
    assert resp.status_code == status
    assert resp.json()["error"]["message"] == msg


# --- Profil --------------------------------------------------------------------

def test_profile(client):
    assert client.get("/api/v1/profile").json()["household_size"] == 1
    resp = client.patch("/api/v1/profile", json={"dietary_preferences": [" végétarien "], "max_prep_minutes": 30})
    assert resp.status_code == 200
    assert resp.json()["dietary_preferences"] == ["végétarien"]
    assert client.patch("/api/v1/profile", json={"max_prep_minutes": 2}).status_code == 422
    assert client.patch("/api/v1/profile", json={"household_size": None}).status_code == 422


# --- Client Supabase Auth (HTTP simulé) ----------------------------------------

def _auth_client(handler) -> SupabaseAuthClient:
    return SupabaseAuthClient(get_settings(), httpx.Client(transport=httpx.MockTransport(handler)))


SESSION = {
    "access_token": "jwt", "refresh_token": "r", "expires_in": 3600, "token_type": "bearer",
    "user": {"id": "11111111-1111-1111-1111-111111111111", "email": "a@x.dev"},
}


def test_sign_in_success_and_request_shape():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["apikey"] = str(req.url), req.headers["apikey"]
        return httpx.Response(200, json=SESSION)

    session = _auth_client(handler).sign_in("a@x.dev", "secret123")
    assert session.access_token == "jwt"
    assert seen["url"].endswith("/auth/v1/token?grant_type=password")
    assert seen["apikey"] == get_settings().supabase_anon_key


def test_sign_in_bad_credentials_is_401():
    handler = lambda _: httpx.Response(400, json={"error_code": "invalid_credentials", "msg": "Invalid login credentials"})
    with pytest.raises(AppError) as exc:
        _auth_client(handler).sign_in("a@x.dev", "wrong")
    assert exc.value.status == 401


def test_sign_up_with_email_confirmation():
    handler = lambda _: httpx.Response(200, json={"id": "11111111-1111-1111-1111-111111111111", "email": "a@x.dev"})
    res = _auth_client(handler).sign_up("a@x.dev", "secret123", "Alice")
    assert res.email_confirmation_required and res.session is None


def test_get_user_invalid_token():
    handler = lambda _: httpx.Response(401, json={"msg": "invalid JWT"})
    with pytest.raises(AppError) as exc:
        _auth_client(handler).get_user("bad")
    assert exc.value.status == 401


def test_login_endpoint_validation(anon_client):
    resp = anon_client.post("/api/v1/auth/login", json={"email": "pas-un-courriel", "password": "x"})
    assert resp.status_code == 422


def test_health(anon_client):
    assert anon_client.get("/health").json() == {"status": "ok"}
