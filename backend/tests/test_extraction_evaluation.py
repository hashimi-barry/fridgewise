"""Tests du banc d'essai de l'extraction (app/services/extraction/evaluation.py)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.services.extraction.evaluation import (
    ExpectedItem,
    PhotoCase,
    RunRecord,
    estimate_cost,
    expected_as_model_json,
    failed_score,
    load_cases,
    match_items,
    meets_target,
    name_similarity,
    normalize_name,
    quantity_ok,
    score_photo,
    summarize,
)
from app.services.extraction.parsing import parse_extraction

ANNOTATIONS = Path(__file__).resolve().parents[2] / "data" / "eval" / "annotations.json"


def case(*items: ExpectedItem, photo: str = "p.jpg", kind: str = "recu") -> PhotoCase:
    return PhotoCase(photo, kind, tuple(items))


def result(*items: dict):
    return parse_extraction(json.dumps({"items": list(items), "warnings": []}))


def test_normalize_name_ignores_accents_case_and_punctuation():
    assert normalize_name("Lait 2 %") == normalize_name("lait 2%") == "lait 2"
    assert normalize_name("Crème fraîche") == "creme fraiche"
    assert normalize_name("Œufs") == normalize_name("oeufs") == "oeufs"  # ligature œ
    assert normalize_name("Bœuf haché") == "boeuf hache"


def test_name_similarity_tolerates_small_differences_only():
    assert name_similarity("Yogourt grec", "yogourt grec nature") >= 0.8
    assert name_similarity("Pomme", "Poire") < 0.8
    assert name_similarity("", "lait") == 0.0


def test_match_items_pairs_best_names_once():
    expected = (ExpectedItem("Lait"), ExpectedItem("Pain"))
    predicted = result({"name": "pain"}, {"name": "lait"}, {"name": "pain"}).items
    pairs = match_items(expected, predicted)
    assert sorted(pairs) == [(0, 1), (1, 0)]  # le second « pain » reste sans équivalent


@pytest.mark.parametrize(
    ("expected", "predicted", "ok"),
    [(100, 104, True), (100, 106, False), (None, None, True), (None, 3, False), (3, None, False)],
)
def test_quantity_ok(expected, predicted, ok):
    assert quantity_ok(expected, predicted) is ok


def test_perfect_answer_scores_everything():
    c = case(ExpectedItem("Lait", 2000, "ml"), ExpectedItem("Fromage", 400, "g", date(2026, 12, 20)))
    r = parse_extraction(expected_as_model_json(c))
    score = score_photo(c, r)
    assert score.matched == 2
    assert score.correct == {"name": 2, "quantity": 2, "unit": 2, "date": 2}
    assert not score.invented and not score.missed and not score.errors


def test_guessing_an_absent_date_is_an_error():
    c = case(ExpectedItem("Lait", 1000, "ml", None))
    r = result({"name": "Lait", "quantity": 1, "unit": "l", "expiry_date": "2026-12-20"})
    score = score_photo(c, r)
    assert score.correct["date"] == 0
    assert score.correct["quantity"] == 1  # 1 l est converti en 1000 ml
    assert "date" in score.errors[0]


def test_unreadable_quantity_must_stay_null():
    c = case(ExpectedItem("Pain", None, None))
    guessed = score_photo(c, result({"name": "Pain", "quantity": 1, "unit": "unit"}))
    assert guessed.correct["quantity"] == 0 and guessed.correct["unit"] == 0
    signalled = score_photo(c, result({"name": "Pain", "quantity": None, "unit": None}))
    assert signalled.correct["quantity"] == 1 and signalled.correct["unit"] == 1


def test_missed_and_invented_items_are_listed():
    c = case(ExpectedItem("Lait", 1000, "ml"), ExpectedItem("Oeufs", 12, "unit"))
    score = score_photo(c, result({"name": "Lait", "quantity": 1, "unit": "l"}, {"name": "Chocolat noir"}))
    assert score.missed == ["Oeufs"]
    assert score.invented == ["Chocolat noir"]
    assert score.expected == 2 and score.predicted == 2 and score.matched == 1


def test_load_cases_converts_to_canonical_units(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps({"photos": [{"photo": "x.jpg", "kind": "frigo", "items": [
        {"name": "Jus", "quantity": 1.5, "unit": "L"}, {"name": "Sucre", "quantity": 2, "unit": "kg"}]}]}))
    items = load_cases(path)[0].items
    assert (items[0].quantity, items[0].unit) == (1500.0, "ml")
    assert (items[1].quantity, items[1].unit) == (2000.0, "g")


def test_load_cases_rejects_unit_without_quantity(tmp_path):
    path = tmp_path / "a.json"
    path.write_text(json.dumps({"photos": [{"photo": "x.jpg", "items": [{"name": "Jus", "unit": "L"}]}]}))
    with pytest.raises(ValueError, match="unité sans quantité"):
        load_cases(path)


def test_shipped_annotations_are_valid_and_oracle_scores_100_percent():
    cases = load_cases(ANNOTATIONS)
    assert cases, "data/eval/annotations.json ne doit pas être vide"
    scores = [score_photo(c, parse_extraction(expected_as_model_json(c))) for c in cases]
    runs = [RunRecord(c.photo, c.kind, "ok") for c in cases]
    summary = summarize(scores, runs)
    assert all(meets_target(summary).values())
    assert summary["overall"]["invented_items"] == 0


def test_summarize_counts_failed_photos_as_errors_and_computes_cost():
    good = case(ExpectedItem("Lait", 1000, "ml"), photo="a.jpg")
    bad = case(ExpectedItem("Pain", 1, "unit"), photo="b.jpg", kind="emballage")
    scores = [score_photo(good, parse_extraction(expected_as_model_json(good))), failed_score(bad)]
    runs = [
        RunRecord("a.jpg", "recu", "ok", latency_s=2.0, input_tokens=1000, output_tokens=200),
        RunRecord("b.jpg", "emballage", "invalid_json", latency_s=1.0, input_tokens=1000, output_tokens=50),
    ]
    summary = summarize(scores, runs, price_in=3.0, price_out=15.0)
    assert summary["overall"]["name_accuracy"] == 0.5
    assert summary["by_kind"]["emballage"]["name_accuracy"] == 0.0
    assert summary["invalid_json_rate"] == 0.5
    assert summary["latency_mean_s"] == 2.0  # seules les réponses valides comptent
    assert summary["cost_usd"] == pytest.approx(estimate_cost(2000, 250, 3.0, 15.0))
    assert not any(meets_target(summary).values())


def test_summarize_without_usage_has_no_cost():
    c = case(ExpectedItem("Lait", 1000, "ml"))
    summary = summarize([score_photo(c, parse_extraction(expected_as_model_json(c)))], [RunRecord("p.jpg", "recu", "ok")])
    assert summary["cost_usd"] is None and summary["input_tokens"] is None
