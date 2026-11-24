"""Liste d'épicerie sur PostgreSQL : fusion des doublons, ajout depuis une recette, achat."""

URL = "/api/v1/shopping-list"


def _names(api, headers, **params):
    return [(i["name"], i["quantity"], i["unit"], i["is_checked"])
            for i in api.get(URL, headers=headers, params=params).json()]


def test_manual_add_merges_duplicates(api, new_user):
    _, alice, _ = new_user()
    first = api.post(URL, headers=alice, json={"name": "Lait", "quantity": 1, "unit": "l"})
    assert first.status_code == 201
    merged = api.post(URL, headers=alice, json={"name": " lait ", "quantity": 500, "unit": "ml"})
    assert merged.json()["id"] == first.json()["id"] and merged.json()["quantity"] == 1500.0
    api.post(URL, headers=alice, json={"name": "Lait", "quantity": 2, "unit": "unit"})  # autre unité : séparé
    sel = api.post(URL, headers=alice, json={"name": "Sel"}).json()
    assert api.post(URL, headers=alice, json={"name": "SEL"}).json()["id"] == sel["id"]  # pas de doublon
    assert _names(api, alice) == [("Lait", 1500.0, "ml", False), ("Lait", 2.0, "unit", False), ("Sel", None, None, False)]


def test_check_clear_and_duplicate_conflict(api, new_user):
    _, alice, _ = new_user()
    pain = api.post(URL, headers=alice, json={"name": "Pain"}).json()
    api.patch(f"{URL}/{pain['id']}", headers=alice, json={"is_checked": True})
    # coché => un nouveau « Pain » peut être ajouté (ce n'est plus un doublon)
    pain2 = api.post(URL, headers=alice, json={"name": "Pain"}).json()
    assert pain2["id"] != pain["id"]
    # décocher l'ancien créerait un doublon
    resp = api.patch(f"{URL}/{pain['id']}", headers=alice, json={"is_checked": False})
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "duplicate"

    assert _names(api, alice, include_checked=False) == [("Pain", None, None, False)]
    assert api.delete(f"{URL}/checked", headers=alice).status_code == 204
    assert _names(api, alice) == [("Pain", None, None, False)]


def test_from_recipe(api, new_user):
    _, alice, _ = new_user()
    oeufs = api.post("/api/v1/inventory", headers=alice, json={"name": "Oeufs", "quantity": 2, "unit": "unit"}).json()
    lait = api.post("/api/v1/inventory", headers=alice, json={"name": "Lait", "quantity": 1, "unit": "l"}).json()
    api.post(URL, headers=alice, json={"name": "Ciboulette", "quantity": 5, "unit": "g"})  # déjà dans la liste

    recipe = api.post("/api/v1/recipes", headers=alice, json={
        "title": "Omelette", "instructions": ["Cuire"],
        "ingredients": [
            {"name": "Oeufs", "quantity": 2, "unit": "unit", "inventory_item_id": oeufs["id"]},
            {"name": "Lait", "quantity": 100, "unit": "ml", "inventory_item_id": lait["id"]},
            {"name": "Ciboulette", "quantity": 10, "unit": "g"},
            {"name": "Fromage", "quantity": 50, "unit": "g"},
        ]}).json()
    # le stock d'oeufs baisse après l'enregistrement de la recette : il en manque 1
    api.patch(f"/api/v1/inventory/{oeufs['id']}", headers=alice, json={"quantity": 1})

    resp = api.post(f"{URL}/from-recipe/{recipe['id']}", headers=alice)
    assert resp.status_code == 201, resp.text
    added = {(i["name"], i["quantity"]) for i in resp.json()["items"]}
    assert added == {("Ciboulette", 15.0), ("Fromage", 50.0), ("Oeufs", 1.0)}  # lait : assez en stock
    assert all(i["recipe_id"] for i in resp.json()["items"] if i["name"] != "Ciboulette")

    again = api.post(f"{URL}/from-recipe/{recipe['id']}", headers=alice)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_added"

    api.post(f"/api/v1/recipes/{recipe['id']}/discard", headers=alice)
    other = api.post("/api/v1/recipes", headers=alice, json={
        "title": "X", "instructions": ["Y"], "ingredients": [{"name": "Riz", "quantity": 1, "unit": "kg"}]}).json()
    api.post(f"/api/v1/recipes/{other['id']}/discard", headers=alice)
    assert api.post(f"{URL}/from-recipe/{other['id']}", headers=alice).status_code == 409


def test_purchase_moves_to_inventory(api, admin, new_user):
    user_id, alice, _ = new_user()
    lait = api.post(URL, headers=alice, json={"name": "Lait", "quantity": 2, "unit": "l"}).json()
    resp = api.post(f"{URL}/{lait['id']}/purchase", headers=alice,
                    json={"expiry_date": "2030-01-15", "category": "Produits laitiers"})
    assert resp.status_code == 201, resp.text
    item = resp.json()
    assert (item["name"], item["quantity"], item["unit"], item["expiry_date"]) == ("Lait", 2000.0, "ml", "2030-01-15")
    assert _names(api, alice) == []
    assert api.get(f"/api/v1/inventory/{item['id']}", headers=alice).status_code == 200
    reason = admin.execute("select reason from public.stock_movements where item_id = %s", (item["id"],)).fetchone()
    assert reason["reason"] == "add"

    # sans quantité dans la liste : il faut la donner
    sel = api.post(URL, headers=alice, json={"name": "Sel"}).json()
    missing = api.post(f"{URL}/{sel['id']}/purchase", headers=alice)
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "quantity_required"
    ok = api.post(f"{URL}/{sel['id']}/purchase", headers=alice, json={"quantity": 1, "unit": "kg"})
    assert ok.status_code == 201 and ok.json()["quantity"] == 1000.0


def test_isolation(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()
    item = api.post(URL, headers=alice, json={"name": "Café", "quantity": 1, "unit": "kg"}).json()
    assert api.get(URL, headers=bob).json() == []
    assert api.patch(f"{URL}/{item['id']}", headers=bob, json={"is_checked": True}).status_code == 404
    assert api.delete(f"{URL}/{item['id']}", headers=bob).status_code == 404
    assert api.post(f"{URL}/{item['id']}/purchase", headers=bob).status_code == 404
    # le même nom chez Bob n'est pas un doublon de celui d'Alice
    assert api.post(URL, headers=bob, json={"name": "Café", "quantity": 1, "unit": "kg"}).status_code == 201
    api.delete(f"{URL}/checked", headers=bob)
    assert api.get(URL, headers=alice).json()[0]["id"] == item["id"]
