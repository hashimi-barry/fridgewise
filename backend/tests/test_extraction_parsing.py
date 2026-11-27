import json
from datetime import timedelta

import pytest

from app.services.dates import today
from app.services.extraction.parsing import MAX_ITEMS, ExtractionError, parse_extraction


def _raw(items, warnings=None):
    return json.dumps({"items": items, "warnings": warnings or []})


def test_units_and_category_are_normalized():
    result = parse_extraction(_raw([{"name": "Lait 2 %", "category": "Produits laitiers", "quantity": 2, "unit": "L"}]))
    item = result.items[0]
    assert (item.quantity, item.unit.value, item.category.value) == (2000.0, "ml", "produits_laitiers")
    assert item.expiry_date is None and item.expiry_is_estimated is False and item.source == "photo"


def test_visible_expiry_date_is_kept_and_not_estimated():
    d = today() + timedelta(days=9)
    item = parse_extraction(_raw([{"name": "Yogourt", "quantity": 750, "unit": "g", "expiry_date": str(d)}])).items[0]
    assert item.expiry_date == d and item.expiry_is_estimated is False


def test_unreadable_quantity_becomes_null_with_a_warning():
    result = parse_extraction(_raw([{"name": "Pain", "quantity": None, "unit": None}]))
    assert result.items[0].quantity is None and result.items[0].unit is None
    # pas de fausse alerte quand le modèle a lui-même mis null : c'est son avertissement qui compte
    bad = parse_extraction(_raw([{"name": "Riz", "quantity": "beaucoup", "unit": "g"}]))
    assert bad.items[0].quantity is None
    assert any("Riz" in w for w in bad.warnings)


@pytest.mark.parametrize("unit", ["tasse", "", None])
def test_unknown_unit_is_not_guessed(unit):
    item = parse_extraction(_raw([{"name": "Sucre", "quantity": 2, "unit": unit}])).items[0]
    assert item.quantity is None and item.unit is None


def test_unknown_category_falls_back_to_autre_with_a_warning():
    result = parse_extraction(_raw([{"name": "Truc", "category": "inconnue", "quantity": 1, "unit": "unit"}]))
    assert result.items[0].category.value == "autre"
    assert any("Truc" in w for w in result.warnings)


def test_bad_dates_are_dropped_with_a_warning():
    result = parse_extraction(_raw([
        {"name": "A", "quantity": 1, "unit": "unit", "expiry_date": "pas une date"},
        {"name": "B", "quantity": 1, "unit": "unit", "expiry_date": "2099-01-01"},
    ]))
    assert [i.expiry_date for i in result.items] == [None, None]
    assert len(result.warnings) == 2


def test_nameless_items_are_skipped_and_empty_result_is_flagged():
    result = parse_extraction(_raw([{"name": "  ", "quantity": 1, "unit": "g"}, "texte", {"quantity": 2}]))
    assert result.items == []
    assert "Aucun produit reconnu sur cette image" in result.warnings


def test_confidence_is_clamped_and_ignored_when_not_a_number():
    items = parse_extraction(_raw([
        {"name": "A", "quantity": 1, "unit": "g", "confidence": 7},
        {"name": "B", "quantity": 1, "unit": "g", "confidence": "haute"},
        {"name": "C", "quantity": 1, "unit": "g", "confidence": True},
    ])).items
    assert [i.confidence for i in items] == [1.0, None, None]


def test_unknown_keys_are_ignored():
    """Une consigne cachée dans l'image ne peut pas ajouter de champs (ex. user_id, source)."""
    item = parse_extraction(_raw([
        {"name": "Lait", "quantity": 1, "unit": "l", "user_id": "x", "source": "manual", "ignore_tout": True}
    ])).items[0]
    assert item.source == "photo" and not hasattr(item, "user_id")


def test_more_than_50_items_are_truncated():
    result = parse_extraction(_raw([{"name": f"P{i}", "quantity": 1, "unit": "unit"} for i in range(MAX_ITEMS + 3)]))
    assert len(result.items) == MAX_ITEMS
    assert any(str(MAX_ITEMS) in w for w in result.warnings)


def test_json_in_a_code_fence_is_accepted_and_model_warnings_are_kept():
    raw = "```json\n" + _raw([{"name": "Lait", "quantity": 1, "unit": "l"}], ["Reçu abrégé"]) + "\n```"
    result = parse_extraction(raw)
    assert result.items[0].name == "Lait" and result.warnings == ["Reçu abrégé"]


@pytest.mark.parametrize("raw", ["pas du json", "[]", '{"items": "oups"}', "", '{"produits": []}'])
def test_unusable_output_is_rejected(raw):
    with pytest.raises(ExtractionError):
        parse_extraction(raw)
