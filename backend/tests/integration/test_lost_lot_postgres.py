"""B10 : une recette dont un lot a disparu (supprimé, ou épuisé par une autre recette) n'est plus consommable."""

from __future__ import annotations


def _lot(api, headers, quantity=6):
    resp = api.post("/api/v1/inventory", headers=headers,
                    json={"name": "Oeufs", "quantity": quantity, "unit": "unit", "category": "oeufs"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _recipe(api, headers, lot_id, title="Omelette", extra=()):
    resp = api.post("/api/v1/recipes", headers=headers, json={
        "title": title, "servings": 1, "prep_minutes": 10, "instructions": ["Battre", "Cuire"],
        "ingredients": [{"name": "Oeufs", "quantity": 3, "unit": "unit", "inventory_item_id": lot_id}, *extra],
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_deleted_lot_blocks_consume(api, admin, new_user):
    _, alice, _ = new_user()
    lot = _lot(api, alice)
    recipe = _recipe(api, alice, lot)
    assert recipe["can_consume"] is True and recipe["ingredients"][0]["lot_removed"] is False

    assert api.delete(f"/api/v1/inventory/{lot}", headers=alice).status_code == 204
    after = api.get(f"/api/v1/recipes/{recipe['id']}", headers=alice).json()
    ing = after["ingredients"][0]
    assert (ing["inventory_item_id"], ing["is_missing"], ing["lot_removed"]) == (None, True, True)
    assert after["can_consume"] is False

    resp = api.post(f"/api/v1/recipes/{recipe['id']}/consume", headers=alice)
    assert resp.status_code == 409, resp.text
    assert "supprimé ou épuisé" in resp.json()["error"]["message"]
    status = admin.execute("select status from public.recipes where id = %s", (recipe["id"],)).fetchone()
    assert status["status"] == "proposed"


def test_lot_exhausted_by_another_recipe(api, new_user):
    _, alice, _ = new_user()
    lot = _lot(api, alice, quantity=3)
    first, second = _recipe(api, alice, lot, "A"), _recipe(api, alice, lot, "B")

    assert api.post(f"/api/v1/recipes/{first['id']}/consume", headers=alice).status_code == 200
    after = api.get(f"/api/v1/recipes/{second['id']}", headers=alice).json()
    assert after["can_consume"] is False and after["ingredients"][0]["lot_removed"] is True
    assert api.post(f"/api/v1/recipes/{second['id']}/consume", headers=alice).status_code == 409


def test_ingredient_missing_from_the_start_does_not_block(api, new_user):
    _, alice, _ = new_user()
    lot = _lot(api, alice)
    recipe = _recipe(api, alice, lot, extra=[{"name": "Ciboulette", "quantity": 5, "unit": "g",
                                               "inventory_item_id": None}])
    chive = recipe["ingredients"][1]
    assert (chive["is_missing"], chive["lot_removed"], recipe["can_consume"]) == (True, False, True)
    assert api.post(f"/api/v1/recipes/{recipe['id']}/consume", headers=alice).status_code == 200


def test_link_flag_is_kept_by_the_database(admin, api, new_user):
    """linked_to_stock est rempli par la base : un client ne peut pas le remettre à faux."""
    _, alice, _ = new_user()
    lot = _lot(api, alice)
    recipe = _recipe(api, alice, lot)
    admin.execute("delete from public.inventory_items where id = %s", (lot,))
    admin.execute("update public.recipe_ingredients set linked_to_stock = false where recipe_id = %s",
                  (recipe["id"],))
    row = admin.execute("select linked_to_stock from public.recipe_ingredients where recipe_id = %s",
                        (recipe["id"],)).fetchone()
    assert row["linked_to_stock"] is True
