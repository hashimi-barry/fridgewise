"""Écran Profil dans l'interface (AppTest)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import login_demo

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
live = pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


def _open(monkeypatch, page: str, *, url: str | None = None) -> AppTest:
    if url:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
        monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", url)
    else:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page(f"views/{page}").run()
    assert not app.exception
    return app


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _successes(at):
    return [s.value for s in at.success]


# --- Profil ---------------------------------------------------------------------


def test_profil_affiche_les_valeurs(monkeypatch):
    at = _open(monkeypatch, "profile.py")
    assert at.number_input(key="fw-profile-household").value == 1
    assert at.checkbox(key="fw-profile-nolimit").value is True  # pas de limite au départ


def test_profil_enregistre(monkeypatch):
    at = _open(monkeypatch, "profile.py")
    at.number_input(key="fw-profile-household").set_value(3)
    at.multiselect(key="fw-profile-excluded").set_value(["arachides"])
    at.checkbox(key="fw-profile-nolimit").uncheck()
    at.number_input(key="fw-profile-minutes").set_value(25)
    _button(at, "Enregistrer").click().run()
    assert any("Profil enregistré" in s for s in _successes(at))
    assert at.number_input(key="fw-profile-household").value == 3
    assert at.multiselect(key="fw-profile-excluded").value == ["arachides"]
    assert at.number_input(key="fw-profile-minutes").value == 25


def test_profil_sans_modification(monkeypatch):
    at = _open(monkeypatch, "profile.py")
    _button(at, "Enregistrer").click().run()
    assert any("Aucune modification" in i.value for i in at.info)


# --- Contre le vrai backend --------------------------------------------------------


@live
def test_vrai_backend_profil_modifie_puis_restaure(monkeypatch):
    at = _open(monkeypatch, "profile.py", url=LIVE_URL)
    before = at.number_input(key="fw-profile-household").value
    at.number_input(key="fw-profile-household").set_value(4 if before != 4 else 2)
    _button(at, "Enregistrer").click().run()
    assert any("Profil enregistré" in s for s in _successes(at))
    at.number_input(key="fw-profile-household").set_value(before)
    _button(at, "Enregistrer").click().run()
    assert at.number_input(key="fw-profile-household").value == before
