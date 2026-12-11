"""Écran : Inscription (``POST /api/v1/auth/signup``).

Le backend connecte directement le nouveau compte : on arrive sur le tableau
de bord. Les mots de passe sont effacés de l'état des widgets après l'envoi.
"""

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.auth import PASSWORD_MAX, PASSWORD_MIN, validate_signup
from fridgewise_ui.components import auth_hero
from fridgewise_ui.text import escape_md

NAME, EMAIL = "fw-signup-name", "fw-signup-email"
PASSWORD, CONFIRM = "fw-signup-password", "fw-signup-confirm"


def _submit() -> None:
    result = validate_signup(
        st.session_state.get(EMAIL, ""),
        st.session_state.get(PASSWORD, ""),
        st.session_state.get(CONFIRM, ""),
        st.session_state.get(NAME, ""),
    )
    st.session_state[PASSWORD] = ""
    st.session_state[CONFIRM] = ""
    if result.request is None:
        st.session_state[state.FORM_ERRORS] = result.errors
        return
    try:
        get_api().signup(result.request)
    except ApiError as error:
        details = tuple(d.message for d in error.details[:3])
        st.session_state[state.FORM_ERRORS] = (error.message, *details)
        return
    st.session_state[state.FORM_ERRORS] = ()
    name = result.request.display_name or result.request.email
    state.set_flash("success", f"Compte créé. Bienvenue, {name} !")


auth_hero(
    "Créez votre compte",
    "Trente secondes, et votre inventaire est prêt à se remplir.",
)
st.space("small")

with st.form("fw-signup-form", border=True, enter_to_submit=True):
    st.subheader("Inscription")
    st.text_input("Prénom ou pseudo (facultatif)", key=NAME, max_chars=80, autocomplete="nickname")
    st.text_input(
        "Courriel", key=EMAIL, type="email", placeholder="vous@exemple.ca", autocomplete="email"
    )
    st.text_input(
        "Mot de passe",
        key=PASSWORD,
        type="password",
        autocomplete="new-password",
        help=f"Entre {PASSWORD_MIN} et {PASSWORD_MAX} caractères.",
    )
    st.text_input(
        "Confirmez le mot de passe", key=CONFIRM, type="password", autocomplete="new-password"
    )
    st.form_submit_button(
        "Créer mon compte",
        type="primary",
        icon=":material/person_add:",
        width="stretch",
        on_click=_submit,
    )

# Affichées une seule fois : elles ne réapparaissent pas sur un autre écran.
for message in st.session_state.get(state.FORM_ERRORS, ()):
    st.error(escape_md(message), icon=":material/error:")
st.session_state[state.FORM_ERRORS] = ()

st.page_link("views/auth_login.py", label="Déjà un compte ? Se connecter", icon=":material/login:")
