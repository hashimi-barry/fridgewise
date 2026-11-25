"""Accès au backend pour les vues : ``get_api()`` et ``ApiError``.

Usage dans une vue ::

    from fridgewise_ui.api import ApiError, get_api

    try:
        items = get_api().list_inventory()
    except ApiError as error:
        show_api_error(error)

Le mode (``mock`` ou ``http``) vient de ``FRIDGEWISE_API_MODE`` : aucune vue ne
change quand on passe du backend simulé au vrai backend.
"""

from __future__ import annotations

import httpx
import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api.base import FridgeWiseApi, SessionStore
from fridgewise_ui.api.errors import ApiError, ErrorDetail
from fridgewise_ui.api.http import HttpApi, build_client
from fridgewise_ui.api.mock import MockApi
from fridgewise_ui.config import api_mode, backend_url
from fridgewise_ui.contracts import AuthSession

__all__ = ["ApiError", "ErrorDetail", "FridgeWiseApi", "backend_label", "get_api"]


class StreamlitSessionStore:
    """Jetons dans ``st.session_state`` : propres à l'onglet, jamais partagés."""

    def get(self) -> AuthSession | None:
        return state.get_auth()

    def set(self, session: AuthSession) -> None:
        state.set_auth(session)

    def clear(self) -> None:
        state.clear_session()


@st.cache_resource(show_spinner=False)
def _shared_client(base_url: str) -> httpx.Client:
    # Partagé entre sessions pour le pool de connexions : ne contient AUCUN jeton.
    return build_client(base_url)


def get_api(store: SessionStore | None = None) -> FridgeWiseApi:
    store = store or StreamlitSessionStore()
    if api_mode() == "mock":
        backend = st.session_state.get(state.MOCK_BACKEND)
        if not isinstance(backend, MockApi):
            backend = MockApi(store)
            st.session_state[state.MOCK_BACKEND] = backend
        return backend
    return HttpApi(_shared_client(backend_url()), store)


def backend_label() -> str:
    """Libellé court pour l'indicateur de connexion (sans chemin ni secret)."""
    if api_mode() == "mock":
        return "simulé"
    return backend_url().split("://", 1)[1]
