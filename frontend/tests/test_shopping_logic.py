"""Logique de la liste d'épicerie (sans Streamlit)."""

from __future__ import annotations

from datetime import date

from fridgewise_ui.contracts import ShoppingItem
from fridgewise_ui.shopping import build_item, build_purchase, describe, split


def _shop(name, checked=False, quantity=None, unit=None):
    return ShoppingItem(
        id=f"id-{name}", name=name, quantity=quantity, unit=unit, recipe_id=None,
        is_checked=checked, created_at="2026-11-26T10:00:00Z",
    )  # fmt: skip


def test_separation_a_acheter_et_panier():
    to_buy, cart = split([_shop("Lait"), _shop("Pain", checked=True), _shop("Sel")])
    assert [i.name for i in to_buy] == ["Lait", "Sel"]
    assert [i.name for i in cart] == ["Pain"]


def test_description():
    assert describe(_shop("Lait", quantity=1500, unit="ml")) == "Lait\u20031,5 l"
    assert describe(_shop("Sel")) == "Sel"


def test_article_sans_quantite_ignore_l_unite():
    assert build_item(" Sel ", None, "g").payload() == {"name": "Sel"}


def test_article_avec_quantite():
    assert build_item("Lait", 2, "l").payload() == {"name": "Lait", "quantity": 2, "unit": "l"}


def test_achat_toujours_avec_unite_et_date_non_estimee():
    payload = build_purchase(
        category="produits_laitiers", quantity=1, unit="l", expiry_date=date(2026, 12, 5)
    ).payload()
    assert payload == {
        "category": "produits_laitiers", "quantity": 1, "unit": "l",
        "expiry_date": "2026-12-05", "expiry_is_estimated": False,
    }  # fmt: skip
