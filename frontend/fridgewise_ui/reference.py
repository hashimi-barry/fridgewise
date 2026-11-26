"""Données de référence partagées entre écrans (identiques pour tous les utilisateurs)."""

from __future__ import annotations

import streamlit as st

from fridgewise_ui.api import backend_label, get_api
from fridgewise_ui.contracts import CategoryOption


@st.cache_data(ttl=3600, show_spinner=False)
def _categories(_backend: str) -> list[CategoryOption]:
    return get_api().categories()


def categories() -> list[CategoryOption]:
    """Catégories de ``GET /categories`` : liste fermée, sûre à mettre en cache.

    La clé de cache est l'adresse du backend (jamais un jeton ni un utilisateur).
    """
    return _categories(backend_label())
