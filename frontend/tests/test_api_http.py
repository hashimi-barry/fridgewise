"""Client HTTP : en-têtes, erreurs, rafraîchissement du jeton (httpx.MockTransport)."""

from __future__ import annotations

import json

import httpx
import pytest

from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.http import HttpApi
from fridgewise_ui.contracts import InventoryItemCreate, LoginRequest
from tests.conftest import MemoryStore, make_session

ITEM = {
    "id": "aaaaaaaa-0000-0000-0000-000000000001", "name": "Lait 2 %",
    "category": "produits_laitiers", "category_label": "Produits laitiers",
    "quantity": 2000.0, "unit": "ml", "expiry_date": "2026-11-28",
    "expiry_is_estimated": False, "source": "manual",
    "created_at": "2026-11-21T11:00:00Z", "updated_at": "2026-11-21T11:00:00Z",
    "days_until_expiry": 3, "expiry_status": "expiring_soon",
}  # fmt: skip
SESSION_JSON = {
    "access_token": "nouveau-acces", "refresh_token": "nouveau-refresh", "expires_in": 3600,
    "token_type": "bearer", "user": {"id": "u", "email": "a@b.ca"},
}  # fmt: skip


def _error(status, code, message="Message du backend", details=None):
    body = {"error": {"code": code, "message": message, "details": details or []}}
    return httpx.Response(status, json=body)


def _api(handler, store=None) -> tuple[HttpApi, MemoryStore, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    store = store if store is not None else MemoryStore(make_session())
    client = httpx.Client(base_url="http://backend.test", transport=httpx.MockTransport(recording))
    return HttpApi(client, store), store, seen


# --- Succès et en-têtes ----------------------------------------------------------


def test_route_protegee_envoie_le_jeton():
    api, _, seen = _api(lambda r: httpx.Response(200, json=[ITEM]))
    items = api.list_inventory(expiring_within_days=3)
    assert items[0].name == "Lait 2 %"
    assert seen[0].headers["Authorization"] == "Bearer jeton-acces"
    assert seen[0].url.params["expiring_within_days"] == "3"
    assert "category" not in seen[0].url.params


def test_route_publique_sans_jeton():
    api, _, seen = _api(
        lambda r: httpx.Response(200, json=[{"value": "fruits", "label": "Fruits"}])
    )
    api.categories()
    assert "Authorization" not in seen[0].headers


def test_route_protegee_sans_session_ne_part_pas():
    api, _, seen = _api(lambda r: httpx.Response(200, json=[]), store=MemoryStore(None))
    with pytest.raises(ApiError) as exc:
        api.list_inventory()
    assert exc.value.requires_login
    assert seen == []


def test_login_conserve_la_session_et_le_mot_de_passe_part_en_clair_dans_le_corps_seulement():
    api, store, seen = _api(lambda r: httpx.Response(200, json=SESSION_JSON), MemoryStore(None))
    api.login(LoginRequest(email="a@b.ca", password="secret123"))
    assert store.session.access_token.get_secret_value() == "nouveau-acces"
    assert json.loads(seen[0].content) == {"email": "a@b.ca", "password": "secret123"}
    assert "secret123" not in str(seen[0].url)


def test_lot_envoye_au_bon_format():
    api, _, seen = _api(lambda r: httpx.Response(201, json=[ITEM]))
    api.create_items([InventoryItemCreate(name="Lait 2 %", quantity=2, unit="l")])
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/api/v1/inventory/batch"
    assert body["items"][0]["unit"] == "l"


def test_suppression_204():
    api, _, seen = _api(lambda r: httpx.Response(204))
    assert api.delete_item(ITEM["id"]) is None
    assert seen[0].method == "DELETE"


def test_identifiant_suspect_refuse_avant_envoi():
    api, _, seen = _api(lambda r: httpx.Response(200, json=ITEM))
    with pytest.raises(ApiError) as exc:
        api.get_item("../auth/me")
    assert exc.value.code == "invalid_id"
    assert seen == []


# --- Erreurs ------------------------------------------------------------------------


@pytest.mark.parametrize("status", [400, 403, 404, 409, 422, 429, 500, 502, 503])
def test_enveloppe_d_erreur_traduite(status):
    details = [{"field": "quantity", "message": "doit être > 0"}]
    api, _, _ = _api(lambda r: _error(status, "code_x", details=details))
    with pytest.raises(ApiError) as exc:
        api.get_profile()
    assert (exc.value.status, exc.value.code, exc.value.message) == (
        status,
        "code_x",
        "Message du backend",
    )
    assert exc.value.details[0].field == "quantity"


def test_reponse_non_json_message_generique():
    api, _, _ = _api(lambda r: httpx.Response(500, text="<html>Traceback…</html>"))
    with pytest.raises(ApiError) as exc:
        api.get_profile()
    assert "Traceback" not in exc.value.message
    assert exc.value.retryable


def test_reponse_hors_contrat():
    api, _, _ = _api(lambda r: httpx.Response(200, json={"inattendu": True}))
    with pytest.raises(ApiError) as exc:
        api.get_profile()
    assert exc.value.code == "bad_response"


def test_backend_injoignable():
    def down(request):
        raise httpx.ConnectError("refusé")

    api, _, _ = _api(down)
    with pytest.raises(ApiError) as exc:
        api.get_profile()
    assert exc.value.code == "network_error"
    assert api.health() is False


def test_delai_depasse():
    def slow(request):
        raise httpx.ReadTimeout("trop long")

    api, _, _ = _api(slow)
    with pytest.raises(ApiError) as exc:
        api.extract(b"img", "image/jpeg")
    assert exc.value.code == "timeout"


# --- Rafraîchissement du jeton --------------------------------------------------------


def test_token_expire_rafraichit_puis_rejoue():
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/api/v1/auth/refresh":
            assert json.loads(request.content) == {"refresh_token": "jeton-refresh"}
            return httpx.Response(200, json=SESSION_JSON)
        calls["n"] += 1
        if calls["n"] == 1:
            return _error(401, "token_expired")
        assert request.headers["Authorization"] == "Bearer nouveau-acces"
        return httpx.Response(200, json=[ITEM])

    api, store, _ = _api(handler)
    assert len(api.list_inventory()) == 1
    # Le refresh_token est à usage unique : le nouveau remplace l'ancien.
    assert store.session.refresh_token.get_secret_value() == "nouveau-refresh"


def test_rafraichissement_refuse_vide_la_session():
    def handler(request):
        if request.url.path == "/api/v1/auth/refresh":
            return _error(401, "invalid_refresh_token")
        return _error(401, "token_expired")

    api, store, _ = _api(handler)
    with pytest.raises(ApiError) as exc:
        api.list_inventory()
    assert exc.value.code == "session_expired"
    assert exc.value.requires_login
    assert store.cleared


def test_jeton_invalide_vide_la_session_sans_rafraichir():
    api, store, seen = _api(lambda r: _error(401, "unauthenticated"))
    with pytest.raises(ApiError):
        api.get_profile()
    assert store.cleared
    assert all(r.url.path != "/api/v1/auth/refresh" for r in seen)


def test_deconnexion_vide_la_session_meme_si_le_backend_echoue():
    api, store, seen = _api(lambda r: httpx.Response(503))
    api.logout()
    assert store.cleared
    assert json.loads(seen[0].content) == {"refresh_token": "jeton-refresh"}
