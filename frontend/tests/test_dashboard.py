"""Tableau de bord : logique et écran (AppTest)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui.dashboard import greeting_name, meal_moment
from tests.conftest import login_demo, shows

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")


@pytest.mark.parametrize(
    ("hour", "value"),
    [(4, "collation"), (5, "dejeuner"), (10, "dejeuner"), (11, "diner"), (13, "diner"),
     (14, "collation"), (17, "souper"), (20, "souper"), (21, "collation"), (23, "collation")],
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
    assert any(m.value.startswith("#### :material/restaurant: Idée de") for m in at.markdown)


def test_compteur_a_acheter(monkeypatch):
    at = _dashboard(monkeypatch)
    at.switch_page("views/shopping_list.py").run()
    at.text_input(key="fw-shop-name").input("Lait")
    next(b for b in at.button if b.label == "Ajouter à la liste").click().run()
    at.switch_page("views/dashboard.py").run()
    assert {m.label: m.value for m in at.metric}["À acheter"] == "1"


@pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")
def test_vrai_backend_tableau_de_bord(monkeypatch):
    at = _dashboard(monkeypatch, LIVE_URL)
    assert shows(at, "Tableau de bord")
    assert int({m.label: m.value for m in at.metric}["En stock"]) > 0
