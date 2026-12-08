"""Tableau de bord : logique et écran (AppTest)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui import state
from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.mock import MockApi
from fridgewise_ui.dashboard import greeting_name, meal_moment
from fridgewise_ui.recipes import MEAL_LABELS
from tests.conftest import login_demo, shows

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")


@pytest.mark.parametrize(
    ("hour", "value"),
    [(4, "collation"), (5, "dejeuner"), (10, "dejeuner"), (11, "diner"), (13, "diner"),
     (14, "diner"), (15, "collation"), (17, "souper"), (20, "souper"), (21, "collation"),
     (23, "collation")],
)  # fmt: skip
def test_moment_du_repas(hour, value):
    assert meal_moment(datetime(2026, 11, 26, hour, 30)).value == value


def test_valeurs_alignees_sur_le_membre_4():
    values = {meal_moment(datetime(2026, 1, 1, h)).value for h in range(24)}
    assert values == {"dejeuner", "diner", "souper", "collation"}


@pytest.mark.parametrize(
    ("display", "email", "expected"),
    [("Awa", "a@b.ca", "Awa"), (None, "awa.d@exemple.ca", "awa.d"), ("  ", None, "")],
)
def test_prenom_affiche(display, email, expected):
    assert greeting_name(display, email) == expected


def _dashboard(monkeypatch, url: str | None = None) -> AppTest:
    if url:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
        monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", url)
    else:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    at = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    assert not at.exception
    return at


def test_tableau_de_bord(monkeypatch):
    at = _dashboard(monkeypatch)
    assert shows(at, "Tableau de bord")
    assert at.title[0].value.endswith("Démo !")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics == {"En stock": "8", "Bientôt périmés": "3", "Expirés": "1", "À acheter": "0"}
    urgent = [m.value for m in at.markdown if m.value.startswith("**")]
    assert urgent == ["**Yogourt grec**", "**Épinards**", "**Œufs**", "**Poitrines de poulet**"]
    assert any("Que manger maintenant" in m.value for m in at.markdown)


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def test_suggestion_au_clic_seulement(monkeypatch):
    calls = []
    original = MockApi.suggest_recipe

    def spy(self, request):
        calls.append(request)
        return original(self, request)

    monkeypatch.setattr(MockApi, "suggest_recipe", spy)
    at = _dashboard(monkeypatch)
    at.run()
    assert calls == []  # aucune recette créée sans clic
    _button(at, "Me proposer une idée").click().run()
    assert len(calls) == 1
    suggestion = at.session_state[state.SUGGESTION]
    meal = MEAL_LABELS[suggestion.meal_type].upper()
    assert any(c.value == f"IDÉE DE {meal}" for c in at.caption)  # meal_type reçu
    _button(at, "Voir la recette").click().run()
    assert at.session_state[state.CURRENT_RECIPE] == suggestion.recipe.id


def test_autre_suggestion_ecarte_la_precedente(monkeypatch):
    at = _dashboard(monkeypatch)
    _button(at, "Me proposer une idée").click().run()
    first = at.session_state[state.SUGGESTION].recipe.id
    _button(at, "Autre suggestion").click().run()
    second = at.session_state[state.SUGGESTION].recipe.id
    assert second != first
    backend = at.session_state[state.MOCK_BACKEND]
    statuses = {r["id"]: r["status"] for rs in backend._recipes.values() for r in rs.values()}
    assert statuses[first] == "discarded" and statuses[second] == "proposed"


def test_panne_de_suggestion_n_empeche_pas_le_tableau(monkeypatch):
    def down(self, request):
        raise ApiError(502, "llm_unavailable", "Le service de génération ne répond pas")

    monkeypatch.setattr(MockApi, "suggest_recipe", down)
    at = _dashboard(monkeypatch)
    _button(at, "Me proposer une idée").click().run()
    assert any("Suggestion indisponible" in w.value for w in at.warning)
    assert _button(at, "Réessayer")
    assert {m.label for m in at.metric} >= {"En stock", "À acheter"}


def test_suggestion_vide_a_la_deconnexion(monkeypatch):
    at = _dashboard(monkeypatch)
    _button(at, "Me proposer une idée").click().run()
    at.switch_page("views/logout.py").run()
    assert at.session_state[state.SUGGESTION] is None


def test_compteur_a_acheter(monkeypatch):
    at = _dashboard(monkeypatch)
    at.switch_page("views/shopping_list.py").run()
    at.text_input(key="fw-shop-name").input("Lait")
    next(b for b in at.button if b.label == "Ajouter à la liste").click().run()
    at.switch_page("views/dashboard.py").run()
    assert {m.label: m.value for m in at.metric}["À acheter"] == "1"


@pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")
def test_vrai_backend_suggestion(monkeypatch):
    at = _dashboard(monkeypatch, LIVE_URL)
    _button(at, "Me proposer une idée").click().run()
    assert not at.exception
    suggestion = at.session_state[state.SUGGESTION]
    assert suggestion is not None and suggestion.meal_type in MEAL_LABELS


@pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")
def test_vrai_backend_tableau_de_bord(monkeypatch):
    at = _dashboard(monkeypatch, LIVE_URL)
    assert shows(at, "Tableau de bord")
    assert int({m.label: m.value for m in at.metric}["En stock"]) > 0
