import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.recipes import RecipeCreate
from app.services.recipes import can_consume, check_stock, find_excluded_ingredients

LAIT, OEUFS = uuid.uuid4(), uuid.uuid4()
STOCK = {
    LAIT: {"quantity": Decimal("1000"), "unit": "ml"},
    OEUFS: {"quantity": Decimal("6"), "unit": "unit"},
}


def ing(name, qty, unit, item=None):
    return {"name": name, "quantity": Decimal(qty), "unit": unit, "inventory_item_id": item}


# --- Ingrédients exclus ----------------------------------------------------------

@pytest.mark.parametrize(("name", "excluded", "hit"), [
    ("Beurre d'arachide", ["arachides"], True),     # pluriel + mot dans une expression
    ("ARACHIDES grillées", ["arachide"], True),     # majuscules
    ("Crème fraîche", ["creme"], True),             # accents
    ("Fruits de mer", ["fruits de mer"], True),     # expression de plusieurs mots
    ("Mer de sel", ["fruits de mer"], False),       # tous les mots doivent y être
    ("Lait d'avoine", ["noix"], False),
    ("Pomme", ["   "], False),                      # terme vide ignoré
    # Ligatures : « bœuf » et « boeuf » sont le même mot
    ("Boeuf haché", ["bœuf"], True),
    ("Bœuf haché", ["boeuf"], True),
    ("Œufs bio", ["oeuf"], True),
    ("Oeufs bio", ["œufs"], True),
    ("Cœur de laitue", ["coeur"], True),
    ("Ex æquo", ["aequo"], True),
    ("Bœuf haché", ["uf"], False),                  # plus de faux mot « uf »
])
def test_excluded(name, excluded, hit):
    assert bool(find_excluded_ingredients([name], excluded)) is hit


def test_excluded_reports_field():
    problems = find_excluded_ingredients(["Riz", "Sauce aux arachides"], ["arachide"])
    assert problems[0]["field"] == "ingredients.1.name" and problems[0]["code"] == "excluded_ingredient"


# --- Stock -----------------------------------------------------------------------

def test_stock_ok_and_missing_ignored():
    assert check_stock([ing("Lait", 300, "ml", LAIT), ing("Tomate", 2, "unit")], STOCK) == []


def test_stock_problems():
    problems = check_stock([
        ing("Lait", 300, "g", LAIT),                 # mauvaise unité
        ing("Pain", 1, "unit", uuid.uuid4()),        # lot inconnu (ou d'un autre utilisateur)
        ing("Oeufs", 4, "unit", OEUFS),
        ing("Oeufs (dorure)", 3, "unit", OEUFS),     # 4 + 3 > 6 : cumul sur le même lot
    ], STOCK)
    assert [(p["field"], p["code"]) for p in problems] == [
        ("ingredients.0.unit", "unit_mismatch"),
        ("ingredients.1.inventory_item_id", "item_not_found"),
        ("ingredients.2.quantity", "insufficient_stock"),
    ]


def test_can_consume():
    linked = {**ing("Lait", 300, "ml", LAIT), "stock_quantity": Decimal("1000"), "stock_unit": "ml"}
    assert can_consume("proposed", [linked, ing("Tomate", 1, "unit")])
    assert not can_consume("consumed", [linked])
    assert not can_consume("proposed", [{**linked, "stock_quantity": Decimal("100")}])
    assert not can_consume("proposed", [{**linked, "stock_quantity": None}])  # lot disparu


# --- Schéma d'entrée -------------------------------------------------------------

def _body(**overrides):
    return {"title": "Crêpes", "instructions": ["Mélanger", "Cuire"],
            "ingredients": [{"name": "Farine", "quantity": 0.25, "unit": "kg"}], **overrides}


def test_schema_normalizes_units():
    recipe = RecipeCreate.model_validate(_body())
    assert (recipe.ingredients[0].quantity, recipe.ingredients[0].unit) == (Decimal("250.00"), "g")


@pytest.mark.parametrize("overrides", [
    {"instructions": []},
    {"ingredients": []},
    {"title": "  "},
    {"status": "consumed"},                                         # champ inconnu
    {"llm_payload": {"raw": "x" * 70_000}},                         # trop gros
    {"ingredients": [{"name": "Sel", "quantity": 1, "unit": "pincée"}]},
])
def test_schema_rejects(overrides):
    with pytest.raises(ValidationError):
        RecipeCreate.model_validate(_body(**overrides))


def test_can_consume_refuses_a_lost_lot():
    """B10 : lié à un lot à la création, puis lot supprimé ou épuisé (inventory_item_id passé à null)."""
    lost = {"inventory_item_id": None, "linked_to_stock": True, "quantity": 3, "unit": "unit",
            "stock_quantity": None, "stock_unit": None}
    to_buy = {"inventory_item_id": None, "linked_to_stock": False, "quantity": 5, "unit": "g",
              "stock_quantity": None, "stock_unit": None}
    assert can_consume("proposed", [lost]) is False
    assert can_consume("proposed", [to_buy]) is True  # manquant dès le départ : à acheter, pas bloquant
    assert can_consume("proposed", [to_buy, lost]) is False


def test_schema_keeps_llm_details():
    body = RecipeCreate.model_validate(_body(
        justification="  Les épinards périment demain ",
        ingredients=[{"name": "Ciboulette", "quantity": 5, "unit": "g", "optional": True, "substitute": " Persil "}]))
    assert body.justification == "Les épinards périment demain"
    assert (body.ingredients[0].optional, body.ingredients[0].substitute) == (True, "Persil")
    with pytest.raises(ValidationError):
        RecipeCreate.model_validate(_body(ingredients=[{"name": "X", "quantity": 1, "unit": "g",
                                                         "substitute": "y" * 121}]))
    with pytest.raises(ValidationError):
        RecipeCreate.model_validate(_body(justification="z" * 1001))
