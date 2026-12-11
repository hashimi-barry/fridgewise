from datetime import timedelta

from tests.pg_errors import pg_error

from app.services.dates import today


def _add(client, **overrides):
    body = {"name": "Lait", "quantity": 1, "unit": "l", **overrides}
    resp = client.post("/api/v1/inventory", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_converts_units_and_returns_numbers(client):
    item = _add(client, name="  Farine ", quantity=1.5, unit="kg", category="Épicerie sèche")
    assert item["name"] == "Farine"
    assert item["quantity"] == 1500.0 and isinstance(item["quantity"], float)
    assert item["unit"] == "g"
    assert item["source"] == "manual"
    assert item["expiry_status"] == "unknown" and item["days_until_expiry"] is None


def test_expiry_status(client):
    d = today()
    assert _add(client, expiry_date=str(d - timedelta(days=1)))["expiry_status"] == "expired"
    assert _add(client, expiry_date=str(d + timedelta(days=2)))["expiry_status"] == "expiring_soon"
    ok = _add(client, expiry_date=str(d + timedelta(days=10)))
    assert ok["expiry_status"] == "ok" and ok["days_until_expiry"] == 10


def test_list_sorted_and_filtered(client):
    d = today()
    _add(client, name="Riz", unit="g", quantity=500)
    _add(client, name="Yogourt", expiry_date=str(d + timedelta(days=5)))
    _add(client, name="Épinards", unit="g", quantity=200, expiry_date=str(d + timedelta(days=1)))
    names = [i["name"] for i in client.get("/api/v1/inventory").json()]
    assert names == ["Épinards", "Yogourt", "Riz"]
    soon = client.get("/api/v1/inventory", params={"expiring_within_days": 3}).json()
    assert [i["name"] for i in soon] == ["Épinards"]


def test_create_rejects_bad_input(client):
    for body in (
        {"name": "X", "quantity": 1, "unit": "tasse"},
        {"name": "X", "quantity": 0, "unit": "g"},
        {"name": "", "quantity": 1, "unit": "g"},
        {"name": "X", "quantity": 1, "unit": "g", "user_id": "someone-else"},  # champ interdit
        {"name": "X", "quantity": 1, "unit": "g", "expiry_date": "2099-01-01"},
    ):
        resp = client.post("/api/v1/inventory", json=body)
        assert resp.status_code == 422, body
        err = resp.json()["error"]
        assert err["code"] == "validation_error" and err["details"]


def test_batch_create(client):
    resp = client.post("/api/v1/inventory/batch", json={"items": [
        {"name": "Tomates", "quantity": 4, "unit": "unit", "source": "photo", "expiry_is_estimated": True},
        {"name": "Jus", "quantity": 2, "unit": "l", "source": "photo"},
    ]})
    assert resp.status_code == 201
    assert [(i["name"], i["quantity"], i["unit"]) for i in resp.json()] == [("Tomates", 4.0, "unit"), ("Jus", 2000.0, "ml")]
    assert client.post("/api/v1/inventory/batch", json={"items": []}).status_code == 422


def test_patch(client):
    item = _add(client)
    resp = client.patch(f"/api/v1/inventory/{item['id']}", json={"quantity": 50, "unit": "cl"})
    assert resp.status_code == 200 and resp.json()["quantity"] == 500.0
    # unité seule : ambigu => refusé
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={"unit": "g"}).status_code == 422
    # champ non nullable mis à null
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={"name": None}).status_code == 422
    # corps vide
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={}).status_code == 422
    # on peut effacer une date
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={"expiry_date": None}).status_code == 200


def test_get_delete_and_404_format(client):
    item = _add(client)
    assert client.get(f"/api/v1/inventory/{item['id']}").status_code == 200
    assert client.delete(f"/api/v1/inventory/{item['id']}").status_code == 204
    resp = client.get(f"/api/v1/inventory/{item['id']}")
    assert resp.status_code == 404
    assert resp.json() == {"error": {"code": "not_found", "message": "Aliment introuvable dans l'inventaire", "details": None}}
    assert client.delete(f"/api/v1/inventory/{item['id']}").status_code == 404
    assert client.get("/api/v1/inventory/pas-un-uuid").status_code == 422


def test_requires_bearer_token(anon_client):
    resp = anon_client.get("/api/v1/inventory")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthenticated"


def test_database_errors_are_mapped(client, inventory_repo):
    def boom(**_):
        raise pg_error("42501", "new row violates row-level security policy")
    inventory_repo.list = boom
    resp = client.get("/api/v1/inventory")
    assert resp.status_code == 403 and resp.json()["error"]["code"] == "forbidden"

    def unknown(**_):
        raise pg_error("XX000", "secret internals")
    inventory_repo.list = unknown
    resp = client.get("/api/v1/inventory")
    assert resp.status_code == 500 and "secret" not in resp.text


def test_categories(client):
    cats = client.get("/api/v1/categories").json()
    assert {"value": "produits_laitiers", "label": "Produits laitiers", "shelf_life_days": 7} in cats
    assert cats[-1] == {"value": "autre", "label": "Autre", "shelf_life_days": None}
    item = _add(client, category="Produits laitiers")
    assert (item["category"], item["category_label"]) == ("produits_laitiers", "Produits laitiers")
    assert _add(client)["category"] == "autre"  # par défaut
    assert client.post("/api/v1/inventory", json={"name": "X", "quantity": 1, "unit": "g",
                                                  "category": "Bonbons"}).status_code == 422
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={"category": None}).status_code == 422
    assert client.patch(f"/api/v1/inventory/{item['id']}", json={"category": "oeufs"}).json()["category"] == "oeufs"
    assert [i["name"] for i in client.get("/api/v1/inventory", params={"category": "Œufs"}).json()] == ["Lait"]
    assert client.get("/api/v1/inventory", params={"category": "Bonbons"}).status_code == 422


# --- Date proposée pour un aliment sans date (ex. ajouté par photo) ---------------------------

def test_every_category_has_a_shelf_life_entry():
    from app.services.categories import SHELF_LIFE_DAYS, Category

    assert set(SHELF_LIFE_DAYS) == set(Category)
    assert all(days is None or 1 <= days <= 365 for days in SHELF_LIFE_DAYS.values())
    # Les plus fragiles : à cuisiner ou congeler dans les 2 jours (foodsafety.gov)
    assert SHELF_LIFE_DAYS[Category.viandes] <= 2 and SHELF_LIFE_DAYS[Category.poissons] <= 2


def test_estimate_expiry():
    from datetime import date

    from app.services.categories import Category, estimate_expiry

    today = date(2026, 12, 1)
    assert estimate_expiry(Category.legumes, today) == date(2026, 12, 6)
    assert estimate_expiry(Category.oeufs, today) == date(2026, 12, 22)
    assert estimate_expiry(Category.autre, today) is None


def test_categories_expose_shelf_life(client):
    cats = {c["value"]: c["shelf_life_days"] for c in client.get("/api/v1/categories").json()}
    assert cats["legumes"] == 5 and cats["poissons"] == 1 and cats["boissons"] is None


def _in(days: int) -> str:
    from datetime import date, timedelta

    return (date.today() + timedelta(days=days)).isoformat()


def test_estimated_flag_is_kept_on_create(client):
    """Le backend enregistre ce que l'utilisateur confirme, indicateur compris."""
    dated = _add(client, expiry_date=_in(30), expiry_is_estimated=True)
    assert (dated["expiry_date"], dated["expiry_is_estimated"]) == (_in(30), True)


def test_date_typed_by_user_is_no_longer_estimated(client):
    item = _add(client, expiry_date=_in(5), expiry_is_estimated=True)
    url = f"/api/v1/inventory/{item['id']}"
    # Date corrigée par l'utilisateur, sans l'indicateur : ce n'est plus une estimation
    assert client.patch(url, json={"expiry_date": _in(3)}).json()["expiry_is_estimated"] is False
    # L'indicateur envoyé explicitement est respecté
    assert client.patch(url, json={"expiry_date": _in(7), "expiry_is_estimated": True}).json()[
        "expiry_is_estimated"] is True
    # Date effacée : plus d'estimation
    cleared = client.patch(url, json={"expiry_date": None}).json()
    assert (cleared["expiry_date"], cleared["expiry_is_estimated"]) == (None, False)
    # Un changement qui ne touche pas la date garde l'indicateur
    client.patch(url, json={"expiry_date": _in(7), "expiry_is_estimated": True})
    assert client.patch(url, json={"quantity": 2, "unit": "l"}).json()["expiry_is_estimated"] is True
