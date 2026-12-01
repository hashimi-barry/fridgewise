"""Estimation de la date de péremption par catégorie (POST /inventory/batch)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.categories import Category
from app.services.dates import today
from app.services.shelf_life import SHELF_LIFE_DAYS, estimated_expiry, with_estimated_expiry

BATCH = "/api/v1/inventory/batch"
DAY = date(2026, 12, 1)


# --- Règles ------------------------------------------------------------------------

def test_every_category_has_an_entry():
    assert set(SHELF_LIFE_DAYS) == set(Category)


def test_durations_are_plausible():
    for category, days in SHELF_LIFE_DAYS.items():
        assert days is None or 1 <= days <= 365, category


def test_perishables_are_short():
    """Prudence : le frais (viande, poisson) expire avant tout le reste."""
    assert SHELF_LIFE_DAYS[Category.viandes] <= 3 and SHELF_LIFE_DAYS[Category.poissons] <= 3
    assert SHELF_LIFE_DAYS[Category.viandes] < SHELF_LIFE_DAYS[Category.produits_laitiers]


@pytest.mark.parametrize(("category", "expected"), [
    (Category.poissons, date(2026, 12, 3)),
    (Category.oeufs, date(2026, 12, 22)),
    (Category.conserves, date(2027, 12, 1)),
    (Category.boissons, None),
    (Category.autre, None),
])
def test_estimated_expiry(category, expected):
    assert estimated_expiry(category, on=DAY) == expected


def test_estimated_expiry_defaults_to_today():
    assert estimated_expiry(Category.fruits) == today() + timedelta(days=SHELF_LIFE_DAYS[Category.fruits])


def test_given_date_is_never_replaced():
    row = {"category": Category.viandes, "expiry_date": date(2026, 12, 25), "expiry_is_estimated": False}
    assert with_estimated_expiry(row, on=DAY) == row


def test_missing_date_is_estimated_and_flagged():
    row = {"name": "Poulet", "category": Category.viandes, "expiry_date": None, "expiry_is_estimated": False}
    assert with_estimated_expiry(row, on=DAY) == {**row, "expiry_date": date(2026, 12, 3),
                                                  "expiry_is_estimated": True}


def test_no_estimate_leaves_the_row_untouched():
    row = {"category": Category.autre, "expiry_date": None, "expiry_is_estimated": False}
    assert with_estimated_expiry(row, on=DAY) is row


# --- Route POST /inventory/batch ------------------------------------------------------

def test_batch_estimates_missing_dates(client):
    printed = (today() + timedelta(days=30)).isoformat()
    resp = client.post(BATCH, json={"items": [
        {"name": "Saumon", "category": "poissons", "quantity": 400, "unit": "g", "source": "photo"},
        {"name": "Yogourt", "category": "Produits laitiers", "quantity": 750, "unit": "g",
         "expiry_date": printed, "source": "photo"},
        {"name": "Kombucha", "category": "boissons", "quantity": 1, "unit": "l", "source": "photo"},
    ]})
    assert resp.status_code == 201, resp.text
    by_name = {i["name"]: i for i in resp.json()}

    saumon = by_name["Saumon"]
    assert saumon["expiry_date"] == (today() + timedelta(days=2)).isoformat()
    assert saumon["expiry_is_estimated"] is True
    assert saumon["expiry_status"] == "expiring_soon"  # la génération le priorisera

    assert by_name["Yogourt"]["expiry_date"] == printed  # date imprimée : gardée telle quelle
    assert by_name["Yogourt"]["expiry_is_estimated"] is False

    assert by_name["Kombucha"]["expiry_date"] is None  # boissons : pas d'estimation
    assert by_name["Kombucha"]["expiry_status"] == "unknown"


def test_single_create_does_not_estimate(client):
    """POST /inventory (saisie manuelle) : pas d'estimation, la date vide reste un choix de l'utilisateur."""
    resp = client.post("/api/v1/inventory", json={"name": "Poulet", "category": "viandes",
                                                  "quantity": 1, "unit": "kg"})
    assert resp.status_code == 201
    assert resp.json()["expiry_date"] is None and resp.json()["expiry_is_estimated"] is False
