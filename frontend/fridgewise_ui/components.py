"""Composants d'interface réutilisables.

Sécurité (OWASP, XSS) : aucun texte venant de l'utilisateur ou du LLM ne passe
par ``unsafe_allow_html`` ni ``st.html``. Les seuls ``st.html`` de ce module
contiennent du balisage statique écrit ici (squelettes de chargement).

Animations : les conteneurs reçoivent une clé ``fw-*`` ; ``design/styles.css``
cible ces classes stables (``.st-key-fw-*``).
"""

from __future__ import annotations

import re

import streamlit as st

from fridgewise_ui.design.tokens import (
    LOCATIONS,
    expiry_detail,
    expiry_style,
    format_quantity,
)
from fridgewise_ui.navigation import get_spec

_KEY_SAFE = re.compile(r"[^a-zA-Z0-9_-]")


def _safe_key(value: str) -> str:
    """Les clés deviennent des classes CSS : on ne garde que [a-zA-Z0-9_-]."""
    return _KEY_SAFE.sub("-", value)


# --- Structure d'écran -------------------------------------------------------


def page_header(file: str, subtitle: str | None = None, eyebrow: str | None = None) -> None:
    """Titre d'écran tiré du registre (titres et menu restent cohérents)."""
    spec = get_spec(file)
    with st.container(key="fw-header", gap="xxsmall"):
        if eyebrow:
            st.caption(eyebrow.upper())
        st.title(spec.title)
        if subtitle:
            st.markdown(f":gray[{subtitle}]")


def placeholder(file: str, description: str) -> None:
    """Écran en construction : annonce la pièce qui le livrera et ses endpoints."""
    spec = get_spec(file)
    with st.container(border=True, key=f"fw-card-placeholder-{_safe_key(spec.url_path)}"):
        st.badge(f"Pièce {spec.piece}", icon=":material/construction:", color="gray")
        st.write(description)
        if spec.endpoints:
            st.caption("Contrat backend consommé")
            for endpoint in spec.endpoints:
                st.markdown(f"- `{endpoint}`")


# --- Péremption --------------------------------------------------------------


def expiry_badge(status: str | None) -> None:
    """Badge de statut : icône + texte + couleur, jamais la couleur seule."""
    style = expiry_style(status)
    st.badge(style.label, icon=style.icon, color=style.color)


# --- Cartes ------------------------------------------------------------------


def food_card(
    *,
    uid: str,
    name: str,
    quantity: float,
    unit: str,
    expiry_status: str | None,
    days_until_expiry: int | None,
    expiry_is_estimated: bool = False,
    category: str | None = None,
    location: str | None = None,
) -> None:
    """Carte d'un aliment. Les noms de paramètres suivent le contrat du backend.

    ``uid`` identifie la carte de façon unique sur la page (id de l'aliment).
    """
    style = expiry_style(expiry_status)
    status_key = expiry_status if expiry_status in {"expired", "expiring_soon", "ok"} else "unknown"
    with st.container(border=True, key=f"fw-card-{status_key}-{_safe_key(uid)}", gap="xsmall"):
        top = st.container(horizontal=True, vertical_alignment="center", gap="small")
        top.markdown(f"**{name}**")
        top.space("stretch")
        with top:
            st.badge(style.label, icon=style.icon, color=style.color)

        st.markdown(f"### {format_quantity(quantity, unit)}")

        details = []
        if location in LOCATIONS:
            label, icon = LOCATIONS[location]
            details.append(f"{icon} {label}")
        if category:
            details.append(category)
        details.append(f":material/event: {expiry_detail(days_until_expiry, expiry_is_estimated)}")
        st.caption("  ·  ".join(details))


def stat_tile(label: str, value: str | int, *, icon: str, help: str | None = None) -> None:
    """Tuile de statistique (compteurs du tableau de bord)."""
    with st.container(key=f"fw-stat-{_safe_key(label)}"):
        st.metric(label, value, icon=icon, help=help, border=True)


# --- États --------------------------------------------------------------------


def empty_state(title: str, message: str, *, icon: str = ":material/inventory_2:") -> None:
    """Message accueillant quand une liste est vide, avec une piste d'action."""
    with st.container(border=True, key=f"fw-empty-{_safe_key(title)}"):
        st.markdown(f"## {icon}")
        st.markdown(f"**{title}**")
        st.caption(message)


_SKELETON = (
    '<div class="fw-skeleton fw-skeleton--title"></div>'
    '<div class="fw-skeleton"></div>'
    '<div class="fw-skeleton fw-skeleton--short"></div>'
)


def loading_skeleton(cards: int = 3) -> None:
    """Squelettes animés pendant un appel lent (LLM). Balisage statique uniquement."""
    grid = st.grid("auto", min_column_width=240, key="fw-grid-skeleton")
    for index in range(cards):
        with grid.container(border=True, key=f"fw-skeleton-{index}"):
            st.html(_SKELETON)


# --- Backend ------------------------------------------------------------------


@st.cache_data(ttl=20, show_spinner=False)
def _backend_reachable(label: str) -> bool:
    """Ping de ``/health`` (public, non lié à un utilisateur) mis en cache 20 s."""
    from fridgewise_ui.api import get_api  # import local : évite un cycle au chargement

    return get_api().health()


def connection_status() -> None:
    """Indicateur discret de la liaison avec le backend (barre latérale)."""
    from fridgewise_ui.api import backend_label

    label = backend_label()
    if label == "simulé":
        st.caption(":material/science: Backend simulé (données fictives)")
    elif _backend_reachable(label):
        st.caption(f":green[:material/cloud_done:] Backend connecté · `{label}`")
    else:
        st.caption(f":red[:material/cloud_off:] Backend injoignable · `{label}`")


def show_api_error(error) -> None:
    """Affiche une ``ApiError`` : message du backend, puis le détail par champ."""
    st.error(error.message, icon=":material/error:")
    for detail in error.details[:5]:
        st.caption(f"• {detail.message}")
    if error.retryable:
        st.caption("Vous pouvez réessayer dans un instant.")
