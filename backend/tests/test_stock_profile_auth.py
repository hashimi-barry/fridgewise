import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import get_settings
from app.errors import AppError
from app.services.auth import AuthService
from tests.pg_errors import pg_error

RECIPE = "aaaaaaaa-0000-0000-0000-000000000001"


# --- Consommation --------------------------------------------------------------

def test_consume_ok(client, stock_repo):
    item_id = str(uuid.uuid4())
    stock_repo.result = {"recipe_id": RECIPE, "consumed": [
        {"item_id": item_id, "name": "Lait", "quantity": 300.0, "unit": "ml", "remaining": 700.0}]}
    resp = client.post(f"/api/v1/recipes/{RECIPE}/consume")
    assert resp.status_code == 200
    assert resp.json()["consumed"][0]["remaining"] == 700.0


@pytest.mark.parametrize(("sqlstate", "status"), [("PT409", 409), ("PT422", 422), ("PT404", 404)])
def test_consume_errors_from_sql_function(client, stock_repo, sqlstate, status):
    msg = "Ingrédient « Oeufs » : stock insuffisant (4.00 unit disponibles, 10.00 unit requis)"
    stock_repo.error = pg_error(sqlstate, msg)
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


# --- Jetons d'accès (sans base) ------------------------------------------------

def _service() -> AuthService:
    return AuthService(db=None, settings=get_settings())  # type: ignore[arg-type]


def _token(**overrides) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(uuid.uuid4()), "email": "a@x.dev", "type": "access", "iss": "fridgewise",
              "iat": now, "exp": now + timedelta(minutes=5), **overrides}
    return jwt.encode(claims, get_settings().jwt_secret.get_secret_value(), algorithm="HS256")


def test_valid_token():
    sub = str(uuid.uuid4())
    assert str(_service().verify_access_token(_token(sub=sub)).id) == sub


@pytest.mark.parametrize("token", [
    _token(exp=datetime.now(UTC) - timedelta(seconds=1)),            # expiré
    _token(type="refresh"),                                           # mauvais type
    _token(iss="autre"),                                              # mauvais émetteur
    jwt.encode({"sub": "x", "type": "access", "iss": "fridgewise", "iat": 0, "exp": 9999999999},
               "une-autre-cle-secrete-de-plus-de-32-caracteres", algorithm="HS256"),  # mauvaise signature
    "pas-un-jwt",
])
def test_rejected_tokens(token):
    with pytest.raises(AppError) as exc:
        _service().verify_access_token(token)
    assert exc.value.status == 401


def test_alg_none_rejected():
    forged = jwt.encode({"sub": str(uuid.uuid4()), "type": "access", "iss": "fridgewise",
                         "iat": 0, "exp": 9999999999}, key=None, algorithm="none")
    with pytest.raises(AppError):
        _service().verify_access_token(forged)


def test_bearer_endpoint_rejects_forged_token(anon_client):
    resp = anon_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer pas-un-jwt"})
    assert resp.status_code == 401


def test_login_endpoint_validation(anon_client):
    resp = anon_client.post("/api/v1/auth/login", json={"email": "pas-un-courriel", "password": "x"})
    assert resp.status_code == 422


def test_health(anon_client):
    assert anon_client.get("/health").json() == {"status": "ok"}
