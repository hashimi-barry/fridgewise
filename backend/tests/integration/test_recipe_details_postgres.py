"""B1 à B3 : justification, statut (obligatoire / facultatif), substitut et note de 1 à 5, sur la vraie base."""

from __future__ import annotations

import json
import uuid

from app.services.llm.factory import get_llm_client
from app.services.llm.fake import FakeLLMClient


def _lot(api, headers, name="Oeufs", quantity=6):
    resp = api.post("/api/v1/inventory", headers=headers, json={"name": name, "quantity": quantity, "unit": "unit"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _recipe(api, headers, lot_id, **extra):
    body = {"title": "Omelette", "servings": 1, "prep_minutes": 10, "instructions": ["Battre", "Cuire"],
            "ingredients": [
                {"name": "Oeufs", "quantity": 3, "unit": "unit", "inventory_item_id": lot_id},
                {"name": "Ciboulette", "quantity": 5, "unit": "g", "optional": True, "substitute": "Persil"}],
            **extra}
    return api.post("/api/v1/recipes", headers=headers, json=body)


def test_details_are_saved_and_returned(api, new_user):
    _, alice, _ = new_user()
    resp = _recipe(api, alice, _lot(api, alice), justification="Les oeufs périment bientôt")
    assert resp.status_code == 201, resp.text
    recipe = api.get(f"/api/v1/recipes/{resp.json()['id']}", headers=alice).json()
    assert recipe["justification"] == "Les oeufs périment bientôt"
    assert [(i["name"], i["optional"], i["substitute"]) for i in recipe["ingredients"]] == [
        ("Oeufs", False, None), ("Ciboulette", True, "Persil")]
    assert (recipe["rating"], recipe["rated_at"]) == (None, None)


def test_excluded_substitute_is_refused(api, new_user):
    _, alice, _ = new_user()
    api.patch("/api/v1/profile", headers=alice, json={"excluded_ingredients": ["persil"]})
    resp = _recipe(api, alice, _lot(api, alice))
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "invalid_recipe"
    assert resp.json()["error"]["details"][0]["field"] == "ingredients.1.substitute"


def test_rating(api, new_user):
    _, alice, _ = new_user()
    _, bob, _ = new_user()
    recipe_id = _recipe(api, alice, _lot(api, alice)).json()["id"]
    url = f"/api/v1/recipes/{recipe_id}/rating"

    rated = api.put(url, headers=alice, json={"rating": 4}).json()
    assert rated["rating"] == 4 and rated["rated_at"]
    assert api.put(url, headers=alice, json={"rating": 5}).json()["rating"] == 5  # remplace
    cleared = api.put(url, headers=alice, json={"rating": None}).json()
    assert (cleared["rating"], cleared["rated_at"]) == (None, None)

    for bad in (0, 6, "quatre"):
        assert api.put(url, headers=alice, json={"rating": bad}).status_code == 422
    assert api.put(url, headers=bob, json={"rating": 3}).status_code == 404
    assert api.put(f"/api/v1/recipes/{uuid.uuid4()}/rating", headers=alice, json={"rating": 3}).status_code == 404

    assert api.post(f"/api/v1/recipes/{recipe_id}/consume", headers=alice).status_code == 200
    assert api.put(url, headers=alice, json={"rating": 3}).json()["rating"] == 3  # après le repas

    other = _recipe(api, alice, _lot(api, alice)).json()["id"]
    api.post(f"/api/v1/recipes/{other}/discard", headers=alice)
    assert api.put(f"/api/v1/recipes/{other}/rating", headers=alice, json={"rating": 2}).status_code == 409


def test_generate_end_to_end_keeps_details(api, new_user):
    _, alice, _ = new_user()
    lot = _lot(api, alice)
    answer = json.dumps({
        "titre": "Omelette", "type_repas": "souper", "temps_min": 10,
        "ingredients": [
            {"item_id": lot, "nom": "Oeufs", "quantite": 3, "unite": "unit", "statut": "disponible"},
            {"item_id": None, "nom": "Ciboulette", "quantite": 5, "unite": "g",
             "statut": "manquant_facultatif", "substitut": "Persil"}],
        "etapes": ["Battre", "Cuire"], "justification": "Les oeufs sont à finir"}, ensure_ascii=False)
    api.app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient([answer])
    try:
        resp = api.post("/api/v1/recipes/generate", headers=alice, json={"meal_type": "souper"})
    finally:
        api.app.dependency_overrides.pop(get_llm_client, None)
    assert resp.status_code == 201, resp.text
    recipe = resp.json()["recipe"]
    assert recipe["justification"] == "Les oeufs sont à finir"
    assert [(i["optional"], i["substitute"]) for i in recipe["ingredients"]] == [(False, None), (True, "Persil")]


def test_from_recipe_skips_optional_ingredients(api, new_user):
    """La liste d'épicerie ne reçoit que les ingrédients obligatoires (décision du 2 décembre)."""
    _, alice, _ = new_user()
    resp = _recipe(api, alice, _lot(api, alice), ingredients=[
        {"name": "Oeufs", "quantity": 3, "unit": "unit", "inventory_item_id": _lot(api, alice)},
        {"name": "Crème", "quantity": 200, "unit": "ml"},
        {"name": "Ciboulette", "quantity": 5, "unit": "g", "optional": True, "substitute": "Persil"}])
    assert resp.status_code == 201, resp.text
    added = api.post(f"/api/v1/shopping-list/from-recipe/{resp.json()['id']}", headers=alice)
    assert added.status_code == 201, added.text
    names = [item["name"] for item in api.get("/api/v1/shopping-list", headers=alice).json()]
    assert names == ["Crème"]
