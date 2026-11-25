"""Écran : Connexion.

Pièce 1b : mise en page et formulaire. Le branchement réel sur
``POST /api/v1/auth/login`` arrive à la pièce 3 (le mot de passe n'est jamais
conservé en session, seul le jeton renvoyé par le backend le sera).
"""

import streamlit as st

from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.api.mock import DEMO_EMAIL, DEMO_PASSWORD
from fridgewise_ui.components import show_api_error
from fridgewise_ui.config import demo_mode
from fridgewise_ui.contracts import LoginRequest
from fridgewise_ui.design.theme import LOGO_MARK_PATH

with st.container(key="fw-hero", gap="small"):
    with st.container(key="fw-hero-mark", width=64):
        st.image(str(LOGO_MARK_PATH), width=64)
    st.title("Votre frigo, en plus malin.")
    st.markdown(
        ":gray[Suivez vos aliments, recevez une idée de repas au bon moment "
        "et gaspillez moins, sans y passer de temps.]"
    )

st.space("small")

with st.form("fw-login-form", border=True, enter_to_submit=True):
    st.subheader("Connexion")
    st.text_input("Courriel", type="email", placeholder="vous@exemple.ca", autocomplete="email")
    st.text_input("Mot de passe", type="password", autocomplete="current-password")
    submitted = st.form_submit_button(
        "Se connecter", type="primary", icon=":material/login:", width="stretch"
    )

if submitted:
    st.info(
        "La connexion au backend sera branchée à la pièce 3.",
        icon=":material/construction:",
    )

st.page_link(
    "views/auth_signup.py",
    label="Pas encore de compte ? Créer un compte",
    icon=":material/person_add:",
)

if demo_mode():
    st.divider()
    st.caption("MODE DÉMO — local uniquement, compte demo@fridgewise.dev")
    if st.button("Explorer en mode démo", icon=":material/visibility:", width="stretch"):
        # Compte de démo du backend (database/seed.sql), aussi présent dans le simulé.
        try:
            get_api().login(LoginRequest(email=DEMO_EMAIL, password=DEMO_PASSWORD))
        except ApiError as error:
            show_api_error(error)
        else:
            st.rerun()
