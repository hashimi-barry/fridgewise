"""Point d'entrée de l'interface FridgeWise.

Lancement (depuis ``frontend/``) :
    streamlit run app.py

Ce fichier ne contient aucune logique d'écran : il configure la page,
initialise l'état de session et délègue le routage à ``st.navigation``.
"""

from __future__ import annotations

import streamlit as st

from fridgewise_ui.api import get_api
from fridgewise_ui.components import connection_status
from fridgewise_ui.config import demo_mode
from fridgewise_ui.design import apply_design
from fridgewise_ui.navigation import build_navigation
from fridgewise_ui.state import clear_session, init_state, is_authenticated


def logout() -> None:
    """Écran « Déconnexion » : révoque la session côté backend, vide l'état local,
    puis relance le routage (le menu reconstruit ne montre plus que la connexion)."""
    get_api().logout()
    clear_session()
    st.rerun()


st.set_page_config(page_title="FridgeWise", page_icon=":material/kitchen:", layout="centered")
init_state()
apply_design()

navigation = build_navigation(authenticated=is_authenticated(), logout=logout, demo=demo_mode())
with st.sidebar:
    connection_status()
st.navigation(navigation, position="sidebar").run()
