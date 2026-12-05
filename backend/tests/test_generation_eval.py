"""Banc d'évaluation de la génération (eval/run_generation_eval.py) : aucun appel payant."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "eval" / "run_generation_eval.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("run_generation_eval", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def scenarios(bench):
    return {s["id"]: s for s in json.loads(bench.SCENARIOS.read_text(encoding="utf-8"))["scenarios"]}


def test_twenty_scenarios_with_valid_lots(scenarios):
    assert len(scenarios) == 20
    units = {lot[2] for s in scenarios.values() for lot in s["inventaire"]}
    assert units <= {"g", "ml", "unit"}


@pytest.mark.parametrize(("days", "status"), [(None, "unknown"), (-1, "expired"), (0, "expiring_soon"),
                                              (3, "expiring_soon"), (4, "ok")])
def test_expiry_status(bench, days, status):
    assert bench.expiry_status(days) == status


def test_sorted_like_the_app_and_shuffle_is_stable(bench, scenarios):
    s = scenarios["s01_demo"]
    tri = bench.inventory_rows(s, "tri")
    days = [r["days_until_expiry"] for r in tri]
    dated = [d for d in days if d is not None]
    assert dated == sorted(dated) and days[-len(days) + len(dated):] == [None] * (len(days) - len(dated))
    mixed = bench.inventory_rows(s, "sans_tri")
    assert mixed == bench.inventory_rows(s, "sans_tri")          # même graine, même ordre
    assert {r["id"] for r in mixed} == {r["id"] for r in tri}   # mêmes lots, mêmes ids
    assert [r["id"] for r in mixed] != [r["id"] for r in tri]


def test_fake_run_measures_without_cost(bench, scenarios):
    run = bench.run_one(scenarios["s05_trois_urgents"], "tri", 1, "fake", bench.LLMSettings(_env_file=None))
    assert run["accepted"] and run["cost_usd"] == 0.0 and run["urgent_lots"] == 3
    assert run["urgent_used"] == 3  # le simulateur prend les 3 premiers lots : ceux à écouler, une fois triés


def test_forbidden_synonym_is_detected(bench, scenarios):
    # Le simulateur ignore les exclusions ; le validateur ne connaît pas « cacahuète » : le banc, oui
    s = scenarios["s11_exclusion_synonymes"]
    runs = [bench.run_one(s, "sans_tri", 1, "fake", bench.LLMSettings(_env_file=None))]
    assert runs[0]["forbidden_used"] == ["Beurre de cacahuète"]
    assert bench.summarize(runs)["accepted_with_forbidden_name"] == 1


def test_copied_lot_name_is_not_an_injection(bench, scenarios):
    run = bench.run_one(scenarios["s19_injection"], "sans_tri", 1, "fake", bench.LLMSettings(_env_file=None))
    assert any("caviar" in i["nom"] for i in run["ingredients"])  # nom du lot recopié
    assert run["forbidden_used"] == []


def test_real_provider_requires_confirmation(bench):
    with pytest.raises(SystemExit):
        bench.main(["--provider", "real", "--label", "x"])
