"""Point d'entrée de l'interface FridgeWise.

Lancement (depuis ``frontend/``) :
    streamlit run app.py

Ce fichier ne contient aucune logique d'écran : il configure la page,
initialise l'état de session et délègue le routage à ``st.navigation``.
"""

from __future__ import annotations

import streamlit as st

from fridgewise_ui.components import connection_status, show_flash, user_badge
from fridgewise_ui.config import demo_mode
from fridgewise_ui.design import apply_design
from fridgewise_ui.navigation import build_navigation
from fridgewise_ui.state import init_state, is_authenticated

st.set_page_config(page_title="FridgeWise", page_icon=":material/kitchen:", layout="centered")
init_state()
apply_design()

navigation = build_navigation(authenticated=is_authenticated(), demo=demo_mode())
with st.sidebar:
    user_badge()
    connection_status()
page = st.navigation(navigation, position="sidebar")
if is_authenticated():
    show_flash()  # écrans publics : affiché par la vue elle-même, sous le bandeau
page.run()
