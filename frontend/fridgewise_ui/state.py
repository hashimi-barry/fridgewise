"""État de session centralisé.

Toutes les clés de ``st.session_state`` utilisées par l'application sont
déclarées ici. Aucune vue ne doit inventer sa propre clé : cela évite les
collisions et rend la déconnexion exhaustive.

Sécurité : le jeton d'accès vit uniquement dans la session du navigateur
courant (``st.session_state`` est isolé par onglet). Il n'est jamais mis en
cache partagé (``st.cache_*``), jamais journalisé et jamais affiché.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any

import streamlit as st

# --- Clés de session (source unique) ---------------------------------------
AUTH = "auth"  # AuthSession | None
PENDING_EXTRACTION = "pending_extraction"  # produits extraits en attente de confirmation
CURRENT_RECIPE = "current_recipe"  # recette ouverte dans la vue Recette

# Valeurs initiales. Toute nouvelle clé doit être ajoutée ici.
_DEFAULTS: dict[str, Any] = {
    AUTH: None,
    PENDING_EXTRACTION: None,
    CURRENT_RECIPE: None,
}


@dataclass(frozen=True, slots=True)
class AuthSession:
    """Session authentifiée renvoyée par le backend.

    ``__repr__`` masque le jeton pour qu'il ne fuie pas dans un log ou une
    trace d'erreur affichée.
    """

    access_token: str
    user_id: str
    email: str

    def __repr__(self) -> str:  # pragma: no cover - trivial
        return f"AuthSession(user_id={self.user_id!r}, email={self.email!r}, access_token='***')"


def _store(state: MutableMapping[str, Any] | None) -> MutableMapping[str, Any]:
    """Permet d'injecter un dictionnaire en test, sinon ``st.session_state``."""
    return st.session_state if state is None else state


def init_state(state: MutableMapping[str, Any] | None = None) -> None:
    """Initialise les clés manquantes sans écraser les valeurs existantes."""
    store = _store(state)
    for key, default in _DEFAULTS.items():
        store.setdefault(key, default)


def get_auth(state: MutableMapping[str, Any] | None = None) -> AuthSession | None:
    value = _store(state).get(AUTH)
    return value if isinstance(value, AuthSession) else None


def is_authenticated(state: MutableMapping[str, Any] | None = None) -> bool:
    auth = get_auth(state)
    return auth is not None and bool(auth.access_token)


def set_auth(session: AuthSession, state: MutableMapping[str, Any] | None = None) -> None:
    _store(state)[AUTH] = session


def clear_session(state: MutableMapping[str, Any] | None = None) -> None:
    """Remet toutes les clés connues à leur valeur initiale (déconnexion, 401)."""
    store = _store(state)
    for key, default in _DEFAULTS.items():
        store[key] = default
