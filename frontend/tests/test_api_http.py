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


# --- Génération (membres 2 et 4) --------------------------------------------------------

RECIPE = {
    "id": "bbbbbbbb-0000-0000-0000-000000000001", "title": "Omelette", "servings": 2,
    "prep_minutes": 15, "instructions": ["Battre les œufs."], "status": "proposed",
    "created_at": "2026-12-01T12:00:00Z", "consumed_at": None, "missing_count": 0,
    "can_consume": True,
    "ingredients": [{"id": "cccccccc-0000-0000-0000-000000000001", "position": 0,
                     "name": "Œufs", "quantity": 4.0, "unit": "unit",
                     "inventory_item_id": "aaaaaaaa-0000-0000-0000-000000000002",
                     "is_missing": False, "available_quantity": 12.0}],
}  # fmt: skip
TRACE = {
    "provider": "fake", "prompt_version": "v1", "log_id": None,
    "attempts": [{"attempt": 1, "raw_output": "{}", "accepted": True, "errors": []}],
}  # fmt: skip


def test_generation_envoie_seulement_les_choix_de_l_utilisateur():
    api, _, seen = _api(
        lambda r: httpx.Response(
            201, json={"recipe": RECIPE, "meal_type": "souper", "generation": TRACE}
        )
    )
    from fridgewise_ui.contracts import GenerateRequest

    result = api.generate_recipe(GenerateRequest(meal_type="souper"))
    assert result.recipe.title == "Omelette"
    assert seen[0].url.path == "/api/v1/recipes/generate"
    assert json.loads(seen[0].content) == {"meal_type": "souper"}


def test_echec_de_generation_traduit_sans_nouvel_essai():
    api, _, seen = _api(
        lambda r: _error(422, "generation_failed", "Aucune recette valide n'a pu être générée")
    )
    from fridgewise_ui.contracts import GenerateRequest

    with pytest.raises(ApiError) as exc:
        api.generate_recipe(GenerateRequest())
    assert exc.value.code == "generation_failed"
    assert len(seen) == 1  # aucun nouvel essai automatique


def test_delai_depasse_pendant_la_generation_sans_nouvel_essai():
    seen = []

    def slow(request):
        seen.append(request)
        raise httpx.ReadTimeout("trop long")

    api, _, _ = _api(slow)
    from fridgewise_ui.contracts import TargetRequest

    with pytest.raises(ApiError) as exc:
        api.target_dish(TargetRequest(dish="Pâtes à la crème"))
    assert exc.value.code == "timeout"
    assert len(seen) == 1


def test_plat_cible_incomplet():
    body = {
        "complete": False, "recipe": None,
        "classification": {"available": [], "missing_optional": [],
                           "missing_required": [{"name": "Crème", "quantity": 200.0,
                                                 "unit": "ml", "inventory_item_id": None,
                                                 "substitute": None}]},
        "shopping_list": [{"name": "Crème", "quantity": 200.0, "unit": "ml"}],
        "generation": TRACE,
    }  # fmt: skip
    api, _, seen = _api(lambda r: httpx.Response(200, json=body))
    from fridgewise_ui.contracts import TargetRequest

    result = api.target_dish(TargetRequest(dish="  Pâtes à la crème  "))
    assert json.loads(seen[0].content) == {"dish": "Pâtes à la crème"}
    assert not result.complete and result.shopping_list[0].name == "Crème"


def test_suggestion_sans_type_de_repas_envoye():
    api, _, seen = _api(
        lambda r: httpx.Response(
            201, json={"recipe": RECIPE, "meal_type": "diner", "generation": TRACE}
        )
    )
    from fridgewise_ui.contracts import SuggestionRequest

    result = api.suggest_recipe(SuggestionRequest())
    assert result.meal_type == "diner"
    assert seen[0].url.path == "/api/v1/recipes/suggestion"
    assert json.loads(seen[0].content) == {}


def test_note_envoyee_puis_effacee():
    rated = {**RECIPE, "rating": 4, "rated_at": "2026-12-08T12:00:00Z",
             "justification": "Les épinards expirent demain."}  # fmt: skip
    api, _, seen = _api(lambda r: httpx.Response(200, json=rated))
    from fridgewise_ui.contracts import RecipeRating

    recipe = api.rate_recipe(RECIPE["id"], RecipeRating(rating=4))
    assert recipe.rating == 4 and recipe.justification.startswith("Les épinards")
    assert seen[0].method == "PUT"
    assert seen[0].url.path == f"/api/v1/recipes/{RECIPE['id']}/rating"
    assert json.loads(seen[0].content) == {"rating": 4}
    api.rate_recipe(RECIPE["id"], RecipeRating(rating=None))
    assert json.loads(seen[1].content) == {"rating": None}
