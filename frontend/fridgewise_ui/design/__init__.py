"""Système de design de FridgeWise : jetons, styles et application globale.

Règle : le thème natif (``.streamlit/config.toml``) porte couleurs, polices et
rayons. ``styles.css`` n'ajoute que ce que le thème ne sait pas faire
(animations, survols, ombres). Il cible uniquement les classes stables
``.st-key-fw-*`` générées par les clés de widgets, jamais les classes internes.
"""

from fridgewise_ui.design.theme import apply_design

__all__ = ["apply_design"]
