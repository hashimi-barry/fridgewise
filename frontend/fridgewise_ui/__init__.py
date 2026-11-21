"""Paquet d'interface de FridgeWise (Membre 1 — Frontend).

Règle d'architecture : les vues (``views/``) n'appellent jamais le réseau
directement. Elles passent par ``fridgewise_ui.api`` (pièce 2), qui renvoie des
modèles validés ou lève une erreur typée.
"""

__version__ = "0.1.0"
