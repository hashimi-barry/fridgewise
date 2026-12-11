"""Écran Plat ciblé (AppTest, backend simulé)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui import state
from fridgewise_ui.api.errors import ApiError
from fridgewise_ui.api.mock import MockApi
from tests.conftest import login_demo, plain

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


# --- Plat ciblé ----------------------------------------------------------------------


def _ask(at, dish: str) -> AppTest:
    at.text_input(key="fw-target-dish").input(dish)
    _button(at, "Vérifier mes ingrédients").click().run()
    assert not at.exception
    return at


def test_plat_vide_refuse_sans_appel(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "   ")
    assert any("Indiquez le plat souhaité" in e.value for e in at.error)
    assert at.session_state[state.TARGET_RESULT] is None


def test_plat_incomplet_recette_verrouillee(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "Pâtes à la crème")
    assert any("Il manque 2 ingrédient(s) obligatoire(s)" in plain(w.value) for w in at.warning)
    assert _button(at, "Voir la recette").disabled
    assert any("ou : Cheddar" in t for t in _texts(at))


def test_manquants_du_plat_ajoutes_une_seule_fois(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "Pâtes à la crème")
    add = _button(at, "Ajouter 2 article(s) à la liste")  # les deux obligatoires
    add.click().run()
    assert any("Ajouté à votre liste" in plain(s.value) for s in at.success)
    assert not any(b.label.startswith("Ajouter") and "liste" in b.label for b in at.button)
    at.switch_page("views/shopping_list.py").run()
    labels = [plain(c.label) for c in at.checkbox if (c.key or "").startswith("shop-check-")]
    assert len(labels) == 2
    assert any(label.startswith("Pâtes") for label in labels)


def test_plat_complet_ouvre_la_recette(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "omelette")
    assert any("tout ce qu'il faut" in plain(s.value) for s in at.success)
    button = _button(at, "Voir la recette")
    assert not button.disabled
    button.click().run()
    assert at.session_state[state.CURRENT_RECIPE]
    at.switch_page("views/recipe.py").run()
    assert at.title[0].value.lower().startswith("omelette")


def test_nouvelle_recherche_efface_le_resultat(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "omelette")
    _button(at, "Nouvelle recherche").click().run()
    assert at.session_state[state.TARGET_RESULT] is None


# --- Contre le vrai backend (LLM simulé côté serveur) ------------------------------------


@live
def test_vrai_backend_plat_cible(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py", url=LIVE_URL), "Pâtes à la crème")
    assert at.session_state[state.TARGET_RESULT] is not None
    assert any("Vous avez" in t for t in _texts(at))


def test_echec_au_milieu_ne_renvoie_que_les_lignes_restantes(monkeypatch):
    calls = []
    original = MockApi.add_shopping

    def flaky(self, item):
        calls.append(item.name)
        if len(calls) == 2:
            raise ApiError(503, "database_unavailable", "Base indisponible")
        return original(self, item)

    monkeypatch.setattr(MockApi, "add_shopping", flaky)
    at = _ask(_open(monkeypatch, "target_dish.py"), "Pâtes à la crème")
    _button(at, "Ajouter 2 article(s) à la liste").click().run()
    assert any("Base indisponible" in plain(e.value) for e in at.error)
    _button(at, "Ajouter 1 article(s) à la liste").click().run()
    assert calls == ["Pâtes", "Crème 35 %", "Crème 35 %"]  # Pâtes n'est pas renvoyé
    assert any("Ajouté à votre liste" in plain(s.value) for s in at.success)


def test_plat_complet_sans_bouton_facultatifs(monkeypatch):
    at = _ask(_open(monkeypatch, "target_dish.py"), "omelette")
    assert not any("facultatifs" in b.label for b in at.button)
    assert not at.get("pills")


def test_reverifier_relance_le_meme_plat_sans_le_retaper(monkeypatch):
    calls = []
    original = MockApi.target_dish

    def spy(self, request):
        calls.append(request.dish)
        return original(self, request)

    monkeypatch.setattr(MockApi, "target_dish", spy)
    at = _ask(_open(monkeypatch, "target_dish.py"), "Pâtes à la crème")
    assert calls == ["Pâtes à la crème"]
    _button(at, "Revérifier mon inventaire").click().run()
    assert not at.exception
    assert calls == ["Pâtes à la crème", "Pâtes à la crème"]
    assert at.session_state[state.TARGET_RESULT]["dish"] == "Pâtes à la crème"
