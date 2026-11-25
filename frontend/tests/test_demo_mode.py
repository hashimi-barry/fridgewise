"""Mode démo : désactivé par défaut, et sans effet tant qu'il n'est pas demandé."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui.config import demo_mode
from fridgewise_ui.navigation import private_pages
from fridgewise_ui.state import AUTH, AuthSession

APP = str(Path(__file__).resolve().parent.parent / "app.py")
DEMO_BUTTON = "Explorer en mode démo"


def _run(monkeypatch, *, demo: bool, authenticated: bool = False) -> AppTest:
    if demo:
        monkeypatch.setenv("FRIDGEWISE_DEMO", "1")
    else:
        monkeypatch.delenv("FRIDGEWISE_DEMO", raising=False)
    at = AppTest.from_file(APP, default_timeout=15)
    if authenticated:
        at.session_state[AUTH] = AuthSession(access_token="t", user_id="u", email="e@x.ca")
    return at.run()


@pytest.mark.parametrize("value", ["", "0", "false", "non"])
def test_desactive_par_defaut(monkeypatch, value):
    monkeypatch.setenv("FRIDGEWISE_DEMO", value)
    assert demo_mode() is False


def test_galerie_absente_hors_mode_demo():
    assert "design_gallery.py" not in {p.file for p in private_pages()}
    assert "design_gallery.py" in {p.file for p in private_pages(demo=True)}


def test_pas_de_bouton_demo_par_defaut(monkeypatch):
    at = _run(monkeypatch, demo=False)
    assert all(b.label != DEMO_BUTTON for b in at.button)


def test_galerie_non_routable_hors_mode_demo(monkeypatch):
    at = _run(monkeypatch, demo=False, authenticated=True)
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page("views/design_gallery.py")


def test_bouton_demo_ouvre_le_tableau_de_bord(monkeypatch):
    at = _run(monkeypatch, demo=True)
    next(b for b in at.button if b.label == DEMO_BUTTON).click().run()
    assert not at.exception
    assert any(t.value == "Tableau de bord" for t in at.title)


def test_galerie_s_affiche_sans_erreur(monkeypatch):
    at = _run(monkeypatch, demo=True, authenticated=True)
    at.switch_page("views/design_gallery.py").run()
    assert not at.exception
    assert any(t.value == "Système de design" for t in at.title)
