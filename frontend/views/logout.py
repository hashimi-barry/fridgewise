"""Écran : Déconnexion.

Révoque le refresh_token côté backend (au mieux), vide la session locale, puis
relance le routage : le menu reconstruit ne montre plus que la connexion.
"""

import streamlit as st

from fridgewise_ui.api import get_api
from fridgewise_ui.state import clear_session, set_flash

get_api().logout()
clear_session()
set_flash("info", "Vous êtes déconnecté. À bientôt !")
st.rerun()
