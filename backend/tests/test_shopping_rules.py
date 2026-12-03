import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.shopping import PurchaseRequest, ShoppingItemCreate, ShoppingItemUpdate
from app.services.shopping import shopping_needs

LAIT, OEUFS = uuid.uuid4(), uuid.uuid4()


def ing(name, qty, unit, item=None, stock=None, stock_unit=None):
    return {"name": name, "quantity": Decimal(qty), "unit": unit, "inventory_item_id": item,
            "stock_quantity": None if stock is None else Decimal(stock), "stock_unit": stock_unit}


def _as_tuples(needs):
    return [(n["name"], n["quantity"], n["unit"]) for n in needs]


def test_missing_and_shortfall():
    needs = shopping_needs([
        ing("Ciboulette", 10, "g"),                                     # manquant : tout
        ing("Lait", 300, "ml", LAIT, stock=1000, stock_unit="ml"),      # assez : rien
        ing("Oeufs", 4, "unit", OEUFS, stock=3, stock_unit="unit"),     # manque 1
    ])
    assert _as_tuples(needs) == [("Ciboulette", Decimal(10), "g"), ("Oeufs", Decimal(1), "unit")]


def test_same_item_used_twice_is_summed():
    needs = shopping_needs([
        ing("Oeufs", 4, "unit", OEUFS, stock=6, stock_unit="unit"),
        ing("Oeufs (dorure)", 3, "unit", OEUFS, stock=6, stock_unit="unit"),
    ])
    assert _as_tuples(needs) == [("Oeufs", Decimal(1), "unit")]


def test_lot_gone_or_other_unit_means_buy_everything():
    needs = shopping_needs([
        ing("Lait", 300, "ml", LAIT, stock=None),
        ing("Oeufs", 2, "unit", OEUFS, stock=500, stock_unit="g"),
    ])
    assert _as_tuples(needs) == [("Lait", Decimal(300), "ml"), ("Oeufs", Decimal(2), "unit")]


def test_merges_same_name_and_unit():
    needs = shopping_needs([ing("Tomate", 2, "unit"), ing(" tomate ", 1, "unit"), ing("Tomate", 200, "g")])
    assert _as_tuples(needs) == [("Tomate", Decimal(3), "unit"), ("Tomate", Decimal(200), "g")]


def test_create_schema():
    item = ShoppingItemCreate.model_validate({"name": "Lait", "quantity": 1, "unit": "l"})
    assert (item.quantity, item.unit) == (Decimal("1000.00"), "ml")
    assert ShoppingItemCreate.model_validate({"name": "Sel"}).quantity is None


@pytest.mark.parametrize("body", [
    {"name": "Lait", "quantity": 1},          # quantité sans unité
    {"name": "Lait", "unit": "l"},            # unité sans quantité
    {"name": "Lait", "quantity": 0, "unit": "l"},
    {"name": ""},
])
def test_create_schema_rejects(body):
    with pytest.raises(ValidationError):
        ShoppingItemCreate.model_validate(body)


def test_update_schema():
    assert ShoppingItemUpdate.model_validate({"is_checked": True}).changes() == {"is_checked": True}
    # effacer la quantité efface aussi l'unité
    assert ShoppingItemUpdate.model_validate({"quantity": None}).changes() == {"quantity": None, "unit": None}
    for bad in ({}, {"is_checked": None}, {"unit": "g"}, {"name": None}):
        with pytest.raises(ValidationError):
            ShoppingItemUpdate.model_validate(bad)


def test_purchase_schema():
    assert PurchaseRequest.model_validate({}).quantity is None
    assert PurchaseRequest.model_validate({"quantity": 2, "unit": "kg"}).quantity == Decimal("2000.00")
    with pytest.raises(ValidationError):
        PurchaseRequest.model_validate({"quantity": 2})


def test_optional_ingredients_are_not_bought():
    """Décision d'équipe du 2 décembre : seulement les ingrédients obligatoires."""
    needs = shopping_needs([
        {"name": "Crème", "quantity": 200, "unit": "ml", "inventory_item_id": None},
        {"name": "Basilic", "quantity": 5, "unit": "g", "inventory_item_id": None, "optional": True},
        {"name": "Lait", "quantity": 300, "unit": "ml", "inventory_item_id": "lot", "optional": True,
         "stock_quantity": 100, "stock_unit": "ml"},
    ])
    assert [n["name"] for n in needs] == ["Crème"]
