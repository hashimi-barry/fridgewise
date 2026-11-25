"""Écran Inventaire dans l'interface (AppTest, backend simulé)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import login_demo

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SEED_COUNT = 8  # aliments du compte de démo simulé


@pytest.fixture
def at(monkeypatch) -> AppTest:
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page("views/inventory.py").run()
    assert not app.exception
    return app


def _cards(at: AppTest) -> list[str]:
    """Noms en gras des cartes affichées (un par aliment)."""
    return [m.value.strip("*") for m in at.markdown if m.value.startswith("**")]


def _button(at: AppTest, label: str, index: int = 0):
    return [b for b in at.button if b.label == label][index]


def test_affiche_les_aliments_et_les_compteurs(at):
    assert len(_cards(at)) == SEED_COUNT
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["En stock"] == str(SEED_COUNT)
    assert metrics["Expirés"] == "1"


def test_recherche(at):
    at.text_input(key="fw-inv-query").input("epinard").run()
    assert _cards(at) == ["Épinards"]


def test_filtre_expires(at):
    at.segmented_control(key="fw-inv-status").set_value("Expirés").run()
    assert _cards(at) == ["Yogourt grec"]


def test_filtre_sans_resultat(at):
    at.text_input(key="fw-inv-query").input("introuvable").run()
    assert any("Aucun aliment" in i.value for i in at.info)


def test_ajouter_un_aliment(at):
    _button(at, "Ajouter un aliment").click().run()
    at.text_input(key="add-name").input("Tofu ferme")
    at.number_input(key="add-quantity").set_value(400)
    at.selectbox(key="add-unit").set_value("g")
    _button(at, "Ajouter").click().run()
    assert not at.exception
    assert any("Tofu ferme" in s.value for s in at.success)
    assert "Tofu ferme" in _cards(at)


def test_ajout_sans_nom_refuse(at):
    _button(at, "Ajouter un aliment").click().run()
    _button(at, "Ajouter").click().run()
    assert any("nom" in e.value for e in at.error)
    assert len(_cards(at)) == SEED_COUNT


def test_consommer_tout_retire_l_aliment(at):
    first = _cards(at)[0]
    _button(at, "Utilisé").click().run()
    at.segmented_control(key=next(k for k in _keys(at) if k.startswith("portion-"))).set_value(
        "Tout"
    ).run()
    _button(at, "Confirmer").click().run()
    assert first not in _cards(at)
    assert len(_cards(at)) == SEED_COUNT - 1


def test_consommer_la_moitie_garde_le_reste(at):
    _button(at, "Utilisé").click().run()  # Yogourt grec, 750 g
    _button(at, "Confirmer").click().run()  # « La moitié » par défaut
    assert any("il reste 375 g" in s.value for s in at.success)


def test_supprimer(at):
    first = _cards(at)[0]
    _button(at, "Supprimer").click().run()
    [b for b in at.button if b.label == "Supprimer" and (b.key or "").startswith("delete-ok")][
        0
    ].click().run()
    assert first not in _cards(at)


def test_modifier_le_nom(at):
    _button(at, "Modifier").click().run()
    key = next(k for k in _keys(at) if k.startswith("edit-") and k.endswith("-name"))
    at.text_input(key=key).input("Yogourt nature")
    _button(at, "Enregistrer").click().run()
    assert "Yogourt nature" in _cards(at)


def _keys(at: AppTest) -> list[str]:
    widgets = [*at.text_input, *at.segmented_control, *at.selectbox, *at.number_input]
    return [w.key for w in widgets if w.key]


# --- Contre le vrai backend (facultatif) ----------------------------------------

LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")


@pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")
def test_vrai_backend_ajout_puis_suppression(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
    monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", LIVE_URL)
    app = login_demo(AppTest.from_file(APP, default_timeout=20).run())
    app.switch_page("views/inventory.py").run()
    assert not app.exception
    before = _cards(app)
    assert before, "le seed du backend fournit des aliments"

    name = f"Test {uuid.uuid4().hex[:6]}"
    _button(app, "Ajouter un aliment").click().run()
    app.text_input(key="add-name").input(name)
    app.number_input(key="add-quantity").set_value(2)
    _button(app, "Ajouter").click().run()
    assert name in _cards(app)

    app.text_input(key="fw-inv-query").input(name).run()
    _button(app, "Supprimer").click().run()
    [b for b in app.button if (b.key or "").startswith("delete-ok")][0].click().run()
    app.text_input(key="fw-inv-query").input("").run()
    assert name not in _cards(app)
    assert len(_cards(app)) == len(before)
