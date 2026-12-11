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


def test_generer_ouvre_la_recette_avec_justification(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py")
    at.segmented_control(key="fw-meal-type").set_value("souper")
    at.segmented_control(key="fw-meal-time").set_value("15 min")
    _generate(at)
    assert at.title[0].value.startswith("Poêlée du soir")
    assert any("Pourquoi cette recette" in t for t in _texts(at))
    assert any("Mode simulation" in plain(c.value) for c in at.caption)
    assert not at.expander  # les tentatives du LLM ne sont pas montrées (contrat §1)
    assert any("facultatif" in t and "Herbes séchées" in t for t in _texts(at))


def test_peu_importe_n_envoie_pas_de_type_de_repas(monkeypatch):
    seen = []
    original = MockApi.generate_recipe

    def spy(self, request):
        seen.append(request)
        return original(self, request)

    monkeypatch.setattr(MockApi, "generate_recipe", spy)
    at = _open(monkeypatch, "meal_on_demand.py")
    at.segmented_control(key="fw-meal-type").set_value("peu_importe")
    _generate(at)
    assert seen[0].payload() == {}


def test_inventaire_vide_message_et_lien(monkeypatch):
    def empty(self, request):
        raise ApiError(422, "empty_inventory", "Aucun aliment utilisable")

    monkeypatch.setattr(MockApi, "generate_recipe", empty)
    at = _open(monkeypatch, "meal_on_demand.py")
    _button(at, "Générer une recette").click().run()
    assert any("Aucun aliment utilisable" in plain(e.value) for e in at.error)
    assert any("non périmés" in plain(c.value) for c in at.caption)
    assert any(link.label == "Voir mon inventaire" for link in at.get("page_link"))


def test_delai_depasse_sans_invitation_a_reessayer(monkeypatch):
    def slow(self, request):
        raise ApiError(0, "timeout", "Le serveur met trop de temps à répondre.")

    monkeypatch.setattr(MockApi, "generate_recipe", slow)
    at = _open(monkeypatch, "meal_on_demand.py")
    _button(at, "Générer une recette").click().run()
    captions = [plain(c.value) for c in at.caption]
    assert not any("réessayer dans un instant" in c.lower() for c in captions)
    assert any("Recettes proposées" in c for c in captions)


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


def test_noter_la_recette(monkeypatch):
    at = _generate(_open(monkeypatch, "meal_on_demand.py"))
    recipe_id = at.session_state[state.CURRENT_RECIPE]
    at.feedback(key=f"fw-rating-{recipe_id}").set_value(3).run()  # 4 étoiles
    backend = at.session_state[state.MOCK_BACKEND]
    stored = next(
        r for rs in backend._recipes.values() for r in rs.values() if r["id"] == recipe_id
    )
    assert stored["rating"] == 4


def test_lot_disparu_signale(monkeypatch):
    at = _open(monkeypatch, "meal_on_demand.py")
    _button(at, "Ouvrir").click().run()
    at.switch_page("views/recipe.py").run()
    _remove_lot(at, "Œufs")
    at.run()
    assert any("Retiré de l'inventaire" in plain(w.value) for w in at.warning)
    assert _button(at, "J'ai préparé ce repas").disabled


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
    assert any("vérifiée par FridgeWise" in plain(c.value) for c in at.caption)
    consume = _button(at, "J'ai préparé ce repas")
    if not consume.disabled:
        consume.click().run()
        _button(at, "Confirmer").click().run()
        assert not at.exception
        assert any("Bon appétit" in plain(s.value) for s in at.success)
