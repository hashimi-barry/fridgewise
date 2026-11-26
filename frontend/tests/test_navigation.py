"""Tests du registre d'écrans et du routage, avec l'AppTest officiel de Streamlit."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from fridgewise_ui.navigation import PAGES, private_pages, public_pages
from tests.conftest import login_demo

APP = str(Path(__file__).resolve().parent.parent / "app.py")
TIMEOUT = 15


def _headings(at: AppTest) -> list[str]:
    """Titres visibles (h1 et sous-titres) : identifie l'écran affiché."""
    return [t.value for t in at.title] + [s.value for s in at.subheader]


@pytest.fixture(autouse=True)
def _mock_backend(monkeypatch):
    monkeypatch.setenv("FRIDGEWISE_API_MODE", "mock")


def _app(authenticated: bool) -> AppTest:
    """AppTest lancé ; connecté au compte de démo du backend simulé si demandé."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    return login_demo(at) if authenticated else at


# --- Registre -----------------------------------------------------------------


def test_chaque_ecran_a_son_fichier():
    missing = [p.file for p in PAGES if not p.path.is_file()]
    assert missing == []


def test_url_et_fichiers_uniques():
    assert len({p.url_path for p in PAGES}) == len(PAGES)
    assert len({p.file for p in PAGES}) == len(PAGES)


def test_une_seule_page_par_defaut_par_espace():
    assert sum(p.default for p in public_pages()) == 1
    assert sum(p.default for p in private_pages()) == 1


def test_ecrans_intermediaires_masques():
    hidden = {p.file for p in PAGES if p.hidden}
    assert hidden == {"confirm_extraction.py", "recipe.py"}


def test_chaque_ecran_prive_declare_son_contrat():
    assert all(p.endpoints for p in private_pages())


# --- Routage ------------------------------------------------------------------


def test_anonyme_atterrit_sur_connexion():
    at = _app(authenticated=False).run()
    assert not at.exception
    assert "Connexion" in _headings(at)


def test_connecte_atterrit_sur_tableau_de_bord():
    at = _app(authenticated=True).run()
    assert not at.exception
    assert at.title[0].value == "Tableau de bord"


@pytest.mark.parametrize("spec", private_pages(), ids=lambda s: s.file)
def test_anonyme_ne_peut_pas_ouvrir_un_ecran_prive(spec):
    at = _app(authenticated=False).run()
    # Un écran privé n'est pas enregistré pour un anonyme : il n'est pas routable.
    with pytest.raises(ValueError, match="Could not find a navigation page"):
        at.switch_page(f"views/{spec.file}")


@pytest.mark.parametrize("spec", private_pages(), ids=lambda s: s.file)
def test_chaque_ecran_prive_s_affiche_sans_erreur(spec):
    at = _app(authenticated=True).run()
    at.switch_page(f"views/{spec.file}").run()
    assert not at.exception
    assert spec.title in _headings(at)


@pytest.mark.parametrize("spec", public_pages(), ids=lambda s: s.file)
def test_chaque_ecran_public_s_affiche_sans_erreur(spec):
    at = _app(authenticated=False).run()
    at.switch_page(f"views/{spec.file}").run()
    assert not at.exception
    assert spec.title in _headings(at)
