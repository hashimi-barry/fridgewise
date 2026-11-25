"""Configuration lue depuis l'environnement (aucun secret ici).

``FRIDGEWISE_DEMO=1`` active le mode démo : un bouton « Explorer en mode démo »
sur la connexion et la galerie du système de design. Désactivé par défaut ;
à n'utiliser qu'en local, jamais sur un déploiement accessible publiquement.
"""

from __future__ import annotations

import os

_TRUTHY = {"1", "true", "yes", "on"}


def demo_mode() -> bool:
    return os.environ.get("FRIDGEWISE_DEMO", "").strip().lower() in _TRUTHY
