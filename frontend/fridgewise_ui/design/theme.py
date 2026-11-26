"""Application globale du système de design, appelée une fois par exécution."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

DESIGN_DIR = Path(__file__).resolve().parent
STYLES_PATH = DESIGN_DIR / "styles.css"
LOGO_PATH = DESIGN_DIR / "assets" / "logo.svg"
LOGO_MARK_PATH = DESIGN_DIR / "assets" / "logo-mark.svg"


def apply_design() -> None:
    """Injecte la feuille de style et le logo.

    ``st.html`` reçoit un ``Path`` vers un fichier CSS statique du dépôt :
    Streamlit l'enveloppe dans ``<style>`` sans occuper d'espace. Aucun
    contenu dynamique (utilisateur ou LLM) ne passe jamais par ce canal.
    """
    st.html(STYLES_PATH)
    st.logo(str(LOGO_PATH), icon_image=str(LOGO_MARK_PATH), size="large")
