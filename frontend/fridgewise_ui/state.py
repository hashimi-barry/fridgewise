"""État de session centralisé.

Toutes les clés de ``st.session_state`` utilisées par l'application sont
déclarées ici. Aucune vue ne doit inventer sa propre clé : cela évite les
collisions et rend la déconnexion exhaustive.

Sécurité : les jetons (accès et rafraîchissement) vivent uniquement dans la session du navigateur
courant (``st.session_state`` est isolé par onglet). Ils ne sont jamais mis
en cache partagé (``st.cache_*``), jamais journalisés et jamais affichés
(``SecretStr`` masque leur valeur dans ``repr``).
"""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

import streamlit as st

from fridgewise_ui.contracts.auth import AuthSession

# --- Clés de session (source unique) ---------------------------------------
AUTH = "auth"  # AuthSession | None
PENDING_EXTRACTION = "pending_extraction"  # produits extraits en attente de confirmation
CONFIRM_WORK = "confirm_work"  # lignes de l'écran de confirmation (fusions comprises)
CURRENT_RECIPE = "current_recipe"  # identifiant de la recette ouverte dans la vue Recette
RECIPE_TRACE = "recipe_trace"  # (id de recette, GenerationInfo) de la dernière génération
TARGET_RESULT = "target_result"  # dernier résultat du plat ciblé et articles déjà ajoutés
SUGGESTION = "suggestion"  # dernière suggestion du tableau de bord (une recette enregistrée)
FLASH = "flash"  # (niveau, message) affiché une fois à l'écran suivant
FORM_ERRORS = "form_errors"  # messages d'erreur du dernier formulaire envoyé
OPEN_DIALOG = "open_dialog"  # (type, id) de la fenêtre ouverte, ou None
# Backend simulé (mode mock) : une instance par session de navigateur. Volontairement
# hors de _DEFAULTS pour que la déconnexion ne perde pas les données de démonstration.
MOCK_BACKEND = "mock_backend"

# Valeurs initiales. Toute nouvelle clé doit être ajoutée ici.
_DEFAULTS: dict[str, Any] = {
    AUTH: None,
    PENDING_EXTRACTION: None,
    CONFIRM_WORK: None,
    CURRENT_RECIPE: None,
    RECIPE_TRACE: None,
    TARGET_RESULT: None,
    SUGGESTION: None,
    FLASH: None,
    FORM_ERRORS: (),
    OPEN_DIALOG: None,
}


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
    return auth is not None and bool(auth.access_token.get_secret_value())


def set_auth(session: AuthSession, state: MutableMapping[str, Any] | None = None) -> None:
    _store(state)[AUTH] = session


def clear_session(state: MutableMapping[str, Any] | None = None) -> None:
    """Remet toutes les clés connues à leur valeur initiale (déconnexion, 401)."""
    store = _store(state)
    for key, default in _DEFAULTS.items():
        store[key] = default


FlashLevel = str  # "info" | "success" | "warning"


def set_flash(
    level: FlashLevel, message: str, state: MutableMapping[str, Any] | None = None
) -> None:
    """Message à afficher une seule fois après le prochain rechargement."""
    _store(state)[FLASH] = (level, message)


def pop_flash(state: MutableMapping[str, Any] | None = None) -> tuple[FlashLevel, str] | None:
    store = _store(state)
    value = store.get(FLASH)
    store[FLASH] = None
    return value if isinstance(value, tuple) and len(value) == 2 else None


def open_recipe(recipe_id: str, trace: Any = None) -> None:
    """Recette à afficher dans la vue Recette, avec la trace de sa génération si connue."""
    st.session_state[CURRENT_RECIPE] = recipe_id
    st.session_state[RECIPE_TRACE] = (recipe_id, trace) if trace is not None else None


def forget_suggestion(recipe_id: str) -> None:
    """Efface la suggestion du tableau de bord si c'est cette recette (préparée ou écartée)."""
    suggestion = st.session_state.get(SUGGESTION)
    if getattr(getattr(suggestion, "recipe", None), "id", None) == recipe_id:
        st.session_state[SUGGESTION] = None


def open_dialog(kind: str, target: str | None = None) -> None:
    """Mémorise la fenêtre à afficher (elle reste ouverte jusqu'à fermeture explicite)."""
    st.session_state[OPEN_DIALOG] = (kind, target)


def close_dialog() -> None:
    st.session_state[OPEN_DIALOG] = None
