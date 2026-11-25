"""Configuration lue depuis l'environnement (aucun secret ici).

| Variable                 | Valeurs          | Défaut                          |
|--------------------------|------------------|---------------------------------|
| ``FRIDGEWISE_DEMO``      | 1 / 0            | 0 (désactivé)                   |
| ``FRIDGEWISE_API_MODE``  | ``mock``, ``http`` | ``mock`` si démo, sinon ``http`` |
| ``FRIDGEWISE_BACKEND_URL`` | URL http(s)    | ``http://localhost:8000``       |

``FRIDGEWISE_DEMO=1`` ajoute un bouton « Explorer en mode démo » et la galerie
du système de design. À n'utiliser qu'en local.
"""

from __future__ import annotations

import os
from typing import Literal
from urllib.parse import urlparse

_TRUTHY = {"1", "true", "yes", "on"}
DEFAULT_BACKEND_URL = "http://localhost:8000"

ApiMode = Literal["mock", "http"]


def demo_mode() -> bool:
    return os.environ.get("FRIDGEWISE_DEMO", "").strip().lower() in _TRUTHY


def api_mode() -> ApiMode:
    value = os.environ.get("FRIDGEWISE_API_MODE", "").strip().lower()
    if value in {"mock", "http"}:
        return value  # type: ignore[return-value]
    if value:
        raise ValueError(f"FRIDGEWISE_API_MODE invalide : « {value} » (attendu : mock ou http)")
    return "mock" if demo_mode() else "http"


def backend_url() -> str:
    """URL du backend, validée : schéma http(s) et hôte obligatoires, sans identifiants."""
    value = os.environ.get("FRIDGEWISE_BACKEND_URL", DEFAULT_BACKEND_URL).strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("FRIDGEWISE_BACKEND_URL doit être une URL http(s) complète.")
    if parsed.username or parsed.password:
        raise ValueError("FRIDGEWISE_BACKEND_URL ne doit pas contenir d'identifiants.")
    return value
