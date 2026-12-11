"""Écran : Connexion (``POST /api/v1/auth/login``).

Le traitement se fait dans le rappel du bouton : on lit les champs, on appelle
le backend, puis on efface le mot de passe de l'état des widgets. Le courriel
reste rempli en cas d'erreur ; le mot de passe n'est jamais conservé.
"""

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.api.mock import DEMO_EMAIL, DEMO_PASSWORD
from fridgewise_ui.auth import validate_login
from fridgewise_ui.components import auth_hero, show_flash
from fridgewise_ui.config import demo_mode
from fridgewise_ui.contracts import LoginRequest
from fridgewise_ui.text import GAP, escape_md

EMAIL, PASSWORD = "fw-login-email", "fw-login-password"


def _welcome(email: str) -> None:
    state.set_flash("success", f"Bienvenue ! Vous êtes connecté avec {email}.")


def _submit() -> None:
    result = validate_login(st.session_state.get(EMAIL, ""), st.session_state.get(PASSWORD, ""))
    st.session_state[PASSWORD] = ""
    if result.request is None:
        st.session_state[state.FORM_ERRORS] = result.errors
        return
    try:
        session = get_api().login(result.request)
    except ApiError as error:
        st.session_state[state.FORM_ERRORS] = (error.message,)
        return
    st.session_state[state.FORM_ERRORS] = ()
    _welcome(session.user.email or "")


def _demo() -> None:
    # Compte de démo du backend (database/seed.sql), aussi présent dans le simulé.
    try:
        get_api().login(LoginRequest(email=DEMO_EMAIL, password=DEMO_PASSWORD))
    except ApiError as error:
        st.session_state[state.FORM_ERRORS] = (error.message,)
        return
    st.session_state[state.FORM_ERRORS] = ()
    _welcome(DEMO_EMAIL)


auth_hero(
    "Votre frigo, en plus malin.",
    "Suivez vos aliments, recevez une idée de repas au bon moment "
    "et gaspillez moins, sans y passer de temps.",
)
show_flash()
st.space("small")

with st.form("fw-login-form", border=True, enter_to_submit=True):
    st.subheader("Connexion")
    st.text_input(
        "Courriel", key=EMAIL, type="email", placeholder="vous@exemple.ca", autocomplete="email"
    )
    st.text_input("Mot de passe", key=PASSWORD, type="password", autocomplete="current-password")
    st.form_submit_button(
        "Se connecter", type="primary", icon=":material/login:", width="stretch", on_click=_submit
    )

# Affichées une seule fois : elles ne réapparaissent pas sur un autre écran.
for message in st.session_state.get(state.FORM_ERRORS, ()):
    st.error(escape_md(message), icon=":material/error:")
st.session_state[state.FORM_ERRORS] = ()

st.page_link(
    "views/auth_signup.py",
    label="Pas encore de compte ? Créer un compte",
    icon=":material/person_add:",
)

if demo_mode():
    st.divider()
    st.caption(f"MODE DÉMO{GAP}local uniquement, compte demo@fridgewise.dev")
    st.button(
        "Explorer en mode démo", icon=":material/visibility:", width="stretch", on_click=_demo
    )
