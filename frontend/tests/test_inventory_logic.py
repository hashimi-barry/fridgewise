"""Logique de l'écran Inventaire (sans Streamlit)."""

from __future__ import annotations

from datetime import date

import pytest

from fridgewise_ui.contracts import InventoryItem
from fridgewise_ui.inventory import (
    build_create,
    build_update,
    filter_items,
    remaining_after,
    summarize,
)


def _item(name, status, category="legumes", quantity=200.0, unit="g", expiry=None):
    return InventoryItem(
        id=f"id-{name}", name=name, category=category, category_label="x",
        quantity=quantity, unit=unit, expiry_date=expiry, expiry_is_estimated=True,
        source="manual", created_at="2026-11-25T10:00:00Z", updated_at="2026-11-25T10:00:00Z",
        days_until_expiry=None, expiry_status=status,
    )  # fmt: skip


ITEMS = [
    _item("Yogourt", "expired", "produits_laitiers"),
    _item("Épinards", "expiring_soon"),
    _item("Lait", "ok", "produits_laitiers"),
    _item("Riz", "unknown", "epicerie_seche"),
]


def test_recherche_sans_accents_ni_majuscules():
    assert [i.name for i in filter_items(ITEMS, query="EPINARD")] == ["Épinards"]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("Tout", ["Yogourt", "Épinards", "Lait", "Riz"]),
        ("À consommer vite", ["Yogourt", "Épinards"]),
        ("Expirés", ["Yogourt"]),
        ("Sans date", ["Riz"]),
    ],
)
def test_filtre_par_statut_garde_l_ordre(status, expected):
    assert [i.name for i in filter_items(ITEMS, status=status)] == expected


def test_filtre_par_categorie():
    assert [i.name for i in filter_items(ITEMS, category="produits_laitiers")] == [
        "Yogourt",
        "Lait",
    ]


def test_resume():
    summary = summarize(ITEMS)
    assert (summary.total, summary.expiring_soon, summary.expired) == (4, 1, 1)


@pytest.mark.parametrize(
    ("quantity", "portion", "expected"),
    [(200, 0.5, 100), (3, 0.25, 2.25), (750, 1.0, 0), (1, 0.5, 0.5)],
)
def test_reste_apres_consommation(quantity, portion, expected):
    assert remaining_after(quantity, portion) == expected


@pytest.mark.parametrize("portion", [0, -0.1, 1.5])
def test_part_invalide(portion):
    with pytest.raises(ValueError):
        remaining_after(100, portion)


def test_ajout_manuel_jamais_estime():
    created = build_create(
        name=" Lait ", category="produits_laitiers", quantity=2, unit="l",
        expiry_date=date(2026, 12, 1),
    )  # fmt: skip
    payload = created.payload()
    assert payload["name"] == "Lait"
    assert payload["expiry_is_estimated"] is False
    assert payload["source"] == "manual"


def test_modification_rien_change():
    item = _item("Lait", "ok")
    assert (
        build_update(
            item, name="Lait", category="legumes", quantity=200, unit="g", expiry_date=None
        )
        is None
    )


def test_modification_seulement_les_champs_changes():
    item = _item("Lait", "ok")
    update = build_update(
        item, name="Lait entier", category="legumes", quantity=200, unit="g", expiry_date=None
    )
    assert update.payload() == {"name": "Lait entier"}


def test_quantite_toujours_envoyee_avec_son_unite():
    item = _item("Riz", "ok", quantity=2000, unit="g")
    update = build_update(item, name="Riz", category="legumes", quantity=1.5, unit="kg",
                          expiry_date=None)  # fmt: skip
    assert update.payload() == {"quantity": 1.5, "unit": "kg"}


def test_date_modifiee_n_est_plus_estimee():
    item = _item("Lait", "ok", expiry=date(2026, 12, 1))
    update = build_update(item, name="Lait", category="legumes", quantity=200, unit="g",
                          expiry_date=None)  # fmt: skip
    assert update.payload() == {"expiry_date": None, "expiry_is_estimated": False}


@pytest.mark.parametrize(
    ("quantity", "portion", "unit", "expected"),
    [
        (17, 0.5, "unit", 9),  # pas 8,5 œufs
        (17, 0.25, "unit", 13),
        (2, 0.25, "unit", 1),  # on consomme toujours au moins une unité
        (1, 0.5, "unit", 0.5),  # un seul pain peut rester entamé
        (3, 1.0, "unit", 0),
        (500, 0.5, "g", 250),  # les poids et volumes restent décimaux
        (1.5, 0.5, "l", 0.75),
    ],
)
def test_reste_entier_pour_les_produits_a_l_unite(quantity, portion, unit, expected):
    assert remaining_after(quantity, portion, unit) == expected
