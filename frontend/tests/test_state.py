"""Tests unitaires de l'état de session (sans Streamlit en cours d'exécution)."""

from fridgewise_ui import state
from tests.conftest import make_session


def _session():
    return make_session(access="jeton-test", refresh="refresh-test")


def test_init_cree_toutes_les_cles_sans_ecraser():
    store = {state.AUTH: _session()}
    state.init_state(store)
    assert set(store) >= {state.AUTH, state.PENDING_EXTRACTION, state.CURRENT_RECIPE}
    assert store[state.AUTH] == _session()  # valeur existante conservée


def test_non_authentifie_par_defaut():
    store: dict = {}
    state.init_state(store)
    assert state.is_authenticated(store) is False


def test_valeur_non_typee_n_authentifie_pas():
    # Un dictionnaire arbitraire dans la session ne doit pas ouvrir l'accès.
    store = {state.AUTH: {"access_token": "x"}}
    assert state.is_authenticated(store) is False


def test_jeton_vide_n_authentifie_pas():
    store = {state.AUTH: make_session(access="")}
    assert state.is_authenticated(store) is False


def test_deconnexion_remet_tout_a_zero():
    store: dict = {}
    state.init_state(store)
    state.set_auth(_session(), store)
    store[state.PENDING_EXTRACTION] = [{"nom": "lait"}]
    state.clear_session(store)
    assert state.is_authenticated(store) is False
    assert store[state.PENDING_EXTRACTION] is None


def test_repr_masque_les_jetons():
    text = repr(_session())
    assert "jeton-test" not in text
    assert "refresh-test" not in text
