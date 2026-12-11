"""Parcours d'authentification de bout en bout dans l'interface (AppTest).

Par défaut contre le backend simulé. Avec ``FRIDGEWISE_INTEGRATION_URL``, les
mêmes parcours tournent aussi contre le vrai backend (voir la fin du fichier).
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui import state
from tests.conftest import shows

APP = str(Path(__file__).resolve().parent.parent / "app.py")
DEMO_EMAIL, DEMO_PASSWORD = "demo@fridgewise.dev", "demo1234"


@pytest.fixture
def mock_mode(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")


def _app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=20).run()


def _titles(at: AppTest) -> list[str]:
    return [t.value for t in at.title]


def _errors(at: AppTest) -> list[str]:
    return [e.value for e in at.error]


def _login(at: AppTest, email: str, password: str) -> AppTest:
    at.text_input(key="fw-login-email").input(email)
    at.text_input(key="fw-login-password").input(password)
    return next(b for b in at.button if b.label == "Se connecter").click().run()


def _signup(at: AppTest, email: str, password: str, confirm: str | None = None, name: str = ""):
    at.switch_page("views/auth_signup.py").run()
    at.text_input(key="fw-signup-name").input(name)
    at.text_input(key="fw-signup-email").input(email)
    at.text_input(key="fw-signup-password").input(password)
    at.text_input(key="fw-signup-confirm").input(password if confirm is None else confirm)
    return next(b for b in at.button if b.label == "Créer mon compte").click().run()


# --- Connexion ----------------------------------------------------------------


def test_connexion_reussie_mene_au_tableau_de_bord(mock_mode):
    at = _login(_app(), DEMO_EMAIL, DEMO_PASSWORD)
    assert not at.exception
    assert shows(at, "Tableau de bord")
    assert any("Bienvenue" in s.value for s in at.success)


def test_mauvais_mot_de_passe_reste_sur_la_connexion(mock_mode):
    at = _login(_app(), DEMO_EMAIL, "mauvais-mdp")
    assert not shows(at, "Tableau de bord")
    assert any("incorrect" in e for e in _errors(at))
    # Le courriel reste rempli, le mot de passe est effacé.
    assert at.text_input(key="fw-login-email").value == DEMO_EMAIL
    assert at.text_input(key="fw-login-password").value == ""


def test_courriel_invalide_refuse_sans_appel(mock_mode):
    at = _login(_app(), "pas-un-courriel", "x")
    assert any("courriel valide" in e for e in _errors(at))


def test_champs_vides(mock_mode):
    at = _login(_app(), "", "")
    assert any("Entrez votre courriel" in e for e in _errors(at))


def test_mot_de_passe_jamais_conserve_apres_connexion(mock_mode):
    at = _login(_app(), DEMO_EMAIL, DEMO_PASSWORD)
    assert shows(at, "Tableau de bord")
    # Effacé dans le rappel, avant même de quitter l'écran de connexion.
    try:
        remaining = at.session_state["fw-login-password"]
    except KeyError:
        remaining = ""  # état du widget nettoyé avec l'écran
    assert remaining == ""


def test_erreurs_affichees_une_seule_fois(mock_mode):
    at = _login(_app(), DEMO_EMAIL, "mauvais-mdp")
    assert _errors(at)
    at.switch_page("views/auth_signup.py").run()
    assert _errors(at) == []


# --- Inscription ----------------------------------------------------------------


def test_inscription_connecte_directement(mock_mode):
    at = _signup(_app(), "nouveau@exemple.ca", "motdepasse1", name="Awa")
    assert not at.exception
    assert shows(at, "Tableau de bord")
    assert any("Awa" in s.value for s in at.success)


def test_mots_de_passe_differents(mock_mode):
    at = _signup(_app(), "x@exemple.ca", "motdepasse1", confirm="autre-chose")
    assert any("ne correspondent pas" in e for e in _errors(at))
    assert at.text_input(key="fw-signup-password").value == ""


def test_mot_de_passe_trop_court(mock_mode):
    at = _signup(_app(), "x@exemple.ca", "court")
    assert any("entre 8 et 128" in e for e in _errors(at))


def test_courriel_deja_pris(mock_mode):
    at = _signup(_app(), DEMO_EMAIL, "motdepasse1")
    assert not shows(at, "Tableau de bord")
    assert _errors(at)


# --- Déconnexion et expiration ------------------------------------------------


def test_deconnexion_revient_a_la_connexion(mock_mode):
    at = _login(_app(), DEMO_EMAIL, DEMO_PASSWORD)
    at.switch_page("views/logout.py").run()
    assert "Connexion" in [s.value for s in at.subheader]
    assert any("déconnecté" in i.value for i in at.info)


def test_session_expiree_renvoie_a_la_connexion_avec_message(mock_mode):
    at = _login(_app(), DEMO_EMAIL, DEMO_PASSWORD)
    state.clear_session(at.session_state)
    state.set_flash("warning", "Votre session a expiré.", at.session_state)
    at.run()
    assert "Connexion" in [s.value for s in at.subheader]
    assert any("expiré" in w.value for w in at.warning)


# --- Contre le vrai backend (facultatif) ----------------------------------------

LIVE_URL = os.environ.get("FRIDGEWISE_INTEGRATION_URL")
live = pytest.mark.skipif(not LIVE_URL, reason="FRIDGEWISE_INTEGRATION_URL non défini")


@pytest.fixture
def live_mode(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "http")
    monkeypatch.setenv("FRIDGEWISE_BACKEND_URL", LIVE_URL or "")


@live
def test_vrai_backend_connexion_demo(live_mode):
    at = _login(_app(), DEMO_EMAIL, DEMO_PASSWORD)
    assert not at.exception
    assert shows(at, "Tableau de bord")


@live
def test_vrai_backend_mauvais_mot_de_passe(live_mode):
    at = _login(_app(), DEMO_EMAIL, "mauvais-mdp")
    assert _errors(at)  # message rédigé par le backend


@live
def test_vrai_backend_inscription(live_mode):
    email = f"test-{uuid.uuid4().hex[:8]}@exemple.ca"
    at = _signup(_app(), email, "motdepasse1", name="Test")
    assert not at.exception
    assert shows(at, "Tableau de bord")
