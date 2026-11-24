"""Parcours complet des recettes sur PostgreSQL : enregistrement -> consultation -> consommation."""


def _stock(api, headers, name, quantity, unit):
    resp = api.post("/api/v1/inventory", headers=headers, json={"name": name, "quantity": quantity, "unit": unit})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _body(*ingredients, **extra):
    return {"title": "Omelette", "prep_minutes": 15, "instructions": ["Battre les oeufs", "Cuire 5 min"],
            "ingredients": list(ingredients), **extra}


def test_create_get_consume(api, admin, new_user):
    _, alice, _ = new_user()
    oeufs = _stock(api, alice, "Oeufs", 6, "unit")
    lait = _stock(api, alice, "Lait", 1, "l")

    resp = api.post("/api/v1/recipes", headers=alice, json=_body(
        {"name": "Oeufs", "quantity": 4, "unit": "unit", "inventory_item_id": oeufs},
        {"name": "Ciboulette", "quantity": 10, "unit": "g"},  # manquant
        {"name": "Lait", "quantity": 0.1, "unit": "l", "inventory_item_id": lait},
        llm_payload={"model": "test", "raw": "..."},
    ))
    assert resp.status_code == 201, resp.text
    recipe = resp.json()
    assert recipe["status"] == "proposed" and recipe["can_consume"] is True
    assert [i["name"] for i in recipe["ingredients"]] == ["Oeufs", "Ciboulette", "Lait"]  # ordre conservé
    assert recipe["missing_count"] == 1
    assert recipe["ingredients"][2]["quantity"] == 100.0 and recipe["ingredients"][2]["available_quantity"] == 1000.0
    stored = admin.execute("select llm_payload from public.recipes where id = %s", (recipe["id"],)).fetchone()
    assert stored["llm_payload"]["model"] == "test"

    # le stock baisse ailleurs (repas pris sans recette) => plus consommable, sans erreur
    api.patch(f"/api/v1/inventory/{oeufs}", headers=alice, json={"quantity": 2})
    assert api.get(f"/api/v1/recipes/{recipe['id']}", headers=alice).json()["can_consume"] is False
    assert api.post(f"/api/v1/recipes/{recipe['id']}/consume", headers=alice).status_code == 409
    api.patch(f"/api/v1/inventory/{oeufs}", headers=alice, json={"quantity": 6})

    assert api.post(f"/api/v1/recipes/{recipe['id']}/consume", headers=alice).status_code == 200
    after = api.get(f"/api/v1/recipes/{recipe['id']}", headers=alice).json()
    assert after["status"] == "consumed" and after["consumed_at"] and after["can_consume"] is False
    stock = {i["name"]: i["quantity"] for i in api.get("/api/v1/inventory", headers=alice).json()}
    assert stock == {"Oeufs": 2.0, "Lait": 900.0}
    assert api.post(f"/api/v1/recipes/{recipe['id']}/discard", headers=alice).status_code == 409


def test_validation_rules_and_nothing_saved(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()
    oeufs = _stock(api, alice, "Oeufs", 6, "unit")
    bob_item = _stock(api, bob, "Beurre", 250, "g")
    api.patch("/api/v1/profile", headers=alice, json={"excluded_ingredients": ["arachides"]})

    resp = api.post("/api/v1/recipes", headers=alice, json=_body(
        {"name": "Oeufs", "quantity": 4, "unit": "unit", "inventory_item_id": oeufs},
        {"name": "Oeufs", "quantity": 4, "unit": "unit", "inventory_item_id": oeufs},   # 8 > 6
        {"name": "Beurre", "quantity": 10, "unit": "g", "inventory_item_id": bob_item},  # lot de Bob
        {"name": "Huile d'arachide", "quantity": 10, "unit": "ml"},                      # exclu
    ))
    assert resp.status_code == 422
    err = resp.json()["error"]
    assert err["code"] == "invalid_recipe"
    assert sorted(d["code"] for d in err["details"]) == ["excluded_ingredient", "insufficient_stock", "item_not_found"]
    assert api.get("/api/v1/recipes", headers=alice).json() == []  # rien d'enregistré


def test_list_discard_and_isolation(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()
    ids = []
    for title in ("Soupe", "Salade"):
        resp = api.post("/api/v1/recipes", headers=alice, json=_body(
            {"name": "Tomate", "quantity": 2, "unit": "unit"}, title=title))
        ids.append(resp.json()["id"])

    listing = api.get("/api/v1/recipes", headers=alice).json()
    assert [r["title"] for r in listing] == ["Salade", "Soupe"]  # plus récente d'abord
    assert listing[0]["ingredient_count"] == listing[0]["missing_count"] == 1

    discarded = api.post(f"/api/v1/recipes/{ids[0]}/discard", headers=alice)
    assert discarded.status_code == 200 and discarded.json()["status"] == "discarded"
    assert api.post(f"/api/v1/recipes/{ids[0]}/consume", headers=alice).status_code == 409
    assert [r["title"] for r in api.get("/api/v1/recipes?status=proposed", headers=alice).json()] == ["Salade"]

    assert api.get("/api/v1/recipes", headers=bob).json() == []
    assert api.get(f"/api/v1/recipes/{ids[1]}", headers=bob).status_code == 404
    assert api.post(f"/api/v1/recipes/{ids[1]}/discard", headers=bob).status_code == 404
    assert api.post(f"/api/v1/recipes/{ids[1]}/consume", headers=bob).status_code == 404


def test_deleted_item_becomes_missing(api, new_user):
    _, alice, _ = new_user()
    pain = _stock(api, alice, "Pain", 1, "unit")
    rid = api.post("/api/v1/recipes", headers=alice, json=_body(
        {"name": "Pain", "quantity": 1, "unit": "unit", "inventory_item_id": pain})).json()["id"]
    api.delete(f"/api/v1/inventory/{pain}", headers=alice)
    recipe = api.get(f"/api/v1/recipes/{rid}", headers=alice).json()
    assert recipe["ingredients"][0]["is_missing"] is True and recipe["missing_count"] == 1
