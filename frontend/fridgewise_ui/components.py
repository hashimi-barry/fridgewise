"""Composants d'interface réutilisables.

Sécurité (OWASP, XSS) : aucun composant n'utilise ``unsafe_allow_html`` ni
``st.html``. Les textes venant de l'utilisateur ou du LLM sont toujours rendus
par des primitives qui échappent le HTML.
"""

from __future__ import annotations

import streamlit as st

from fridgewise_ui.navigation import get_spec


def page_header(file: str, subtitle: str | None = None) -> None:
    """Titre d'écran tiré du registre, pour garder titres et menu cohérents."""
    spec = get_spec(file)
    st.title(spec.title)
    if subtitle:
        st.caption(subtitle)


def placeholder(file: str, description: str) -> None:
    """Écran en construction : annonce la pièce qui le livrera et ses endpoints.

    Sert de documentation vivante pour les autres membres pendant le
    développement ; disparaît quand la pièce correspondante est livrée.
    """
    spec = get_spec(file)
    st.info(
        f"Écran prévu à la pièce {spec.piece} du plan frontend.",
        icon=":material/construction:",
    )
    st.write(description)
    if spec.endpoints:
        st.markdown("**Contrat backend consommé :**")
        for endpoint in spec.endpoints:
            st.markdown(f"- `{endpoint}`")
