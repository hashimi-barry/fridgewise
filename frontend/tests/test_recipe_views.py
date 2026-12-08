"""Écrans Repas sur demande et Recette (AppTest, backend simulé)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui import state
from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.mock import MockApi
from tests.conftest import login_demo, plain, shows

APP = str(Path(__file__).resolve().parent.parent / "app.py")
LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
live = pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


def _open(monkeypatch, page: str, *, url: str | None = None) -> AppTest:
    if url:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
        monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", url)
    else:
        monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")
    app = login_demo(AppTest.from_file(APP, default_timeout=30).run())
    app.switch_page(f"views/{page}").run()
    assert not app.exception
    return app


def _button(at, label):
    return next(b for b in at.button if b.label == label)


def _texts(at) -> list[str]:
    return [plain(m.value) for m in at.markdown]


def _generate(at) -> AppTest:
    """Génère puis affiche la recette (AppTest ne suit pas st.switch_page du script)."""
    _button(at, "Générer une recette").click().run()
    assert not at.exception
    assert at.session_state[state.CURRENT_RECIPE]
    at.switch_page("views/recipe.py").run()
    assert not at.exception
    return at


# --- Repas sur demande -------------------------------------------------------------


def test_formulaire_et_recettes_proposees(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py")
    assert at.segmented_control(key="fw-meal-type").value in {
        "dejeuner",
        "diner",
        "souper",
        "collation",
    }
    assert at.segmented_control(key="fw-meal-time").value == "Sans limite"
    assert any("Recettes proposées" == s.value for s in at.subheader)  # recette de démo


def test_generer_ouvre_la_recette_avec_sa_trace(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py")
    at.segmented_control(key="fw-meal-type").set_value("souper")
    at.segmented_control(key="fw-meal-time").set_value("15 min")
    _generate(at)
    assert at.title[0].value.startswith("Poêlée du soir")
    assert any("Comment l'IA a produit cette réponse" in e.label for e in at.expander)
    assert any("acceptée par le validateur" in t for t in _texts(at))


def test_echec_de_generation_message_clair_sans_recette(monkeypatch):
    def refuse(self, request):
        raise ApiError(422, "generation_failed", "Aucune recette valide n'a pu être générée")

    monkeypatch.setattr(MockApi, "generate_recipe", refuse)
    at = _open(monkeypatch, "meal_on_demand.py")
    _button(at, "Générer une recette").click().run()
    assert not at.exception
    assert any("Aucune recette valide" in plain(e.value) for e in at.error)
    assert any("autre type de repas" in plain(c.value) for c in at.caption)
    assert at.session_state[state.CURRENT_RECIPE] is None


# --- Recette -----------------------------------------------------------------------


def test_recette_sans_selection(monkeypatch):
    at = _open(monkeypatch, "recipe.py")
    assert shows(at, "Aucune recette ouverte")


def test_preparer_le_repas_apres_recapitulatif(monkeypatch):
    at = _generate(_open(monkeypatch, "meal_on_demand.py"))
    _button(at, "J'ai préparé ce repas").click().run()
    assert any("Ces quantités seront retirées" in t for t in _texts(at))
    assert any("Épinards" in t and "−100 g" in t for t in _texts(at))
    _button(at, "Confirmer").click().run()
    assert not at.exception
    assert any("Bon appétit" in plain(s.value) for s in at.success)
    assert any("Préparée le" in plain(s.value) for s in at.success)


def test_annuler_ne_retire_rien(monkeypatch):
    at = _generate(_open(monkeypatch, "meal_on_demand.py"))
    _button(at, "J'ai préparé ce repas").click().run()
    _button(at, "Annuler").click().run()
    assert not any("Bon appétit" in plain(s.value) for s in at.success)
    assert _button(at, "J'ai préparé ce repas")  # toujours proposée


def test_pas_cette_fois_ecarte_la_recette(monkeypatch):
    at = _generate(_open(monkeypatch, "meal_on_demand.py"))
    _button(at, "Pas cette fois").click().run()
    assert any("écarté cette recette" in plain(i.value) for i in at.info)
    assert not any(b.label == "J'ai préparé ce repas" for b in at.button)


def _remove_lot(at, name: str) -> None:
    """Supprime un lot directement dans le backend simulé (comme une autre recette)."""
    backend = at.session_state[state.MOCK_BACKEND]
    for lots in backend._items.values():
        for lot_id, lot in list(lots.items()):
            if lot["name"] == name:
                del lots[lot_id]


def test_manquants_de_la_recette_ajoutes_une_seule_fois(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py")
    _button(at, "Ouvrir").click().run()  # « Omelette aux épinards »
    at.switch_page("views/recipe.py").run()
    assert not any(b.label == "Ajouter les manquants à la liste" for b in at.button)
    _remove_lot(at, "Œufs")  # obligatoire disparu : à racheter
    at.run()
    _button(at, "Ajouter les manquants à la liste").click().run()
    assert any("1 article(s) ajouté(s)" in plain(s.value) for s in at.success)
    _button(at, "Ajouter les manquants à la liste").click().run()
    assert any("déjà dans la liste" in plain(i.value) for i in at.info)


# --- Contre le vrai backend (LLM simulé côté serveur) ------------------------------------


@live
def test_vrai_backend_generation_puis_preparation(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py", url=LIVE_URL)
    _generate(at)
    assert at.title and at.title[0].value
    assert any("Comment l'IA a produit cette réponse" in e.label for e in at.expander)
    consume = _button(at, "J'ai préparé ce repas")
    if not consume.disabled:
        consume.click().run()
        _button(at, "Confirmer").click().run()
        assert not at.exception
        assert any("Bon appétit" in plain(s.value) for s in at.success)
