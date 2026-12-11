"""Composants d'interface réutilisables.

Sécurité (OWASP, XSS) : aucun texte venant de l'utilisateur ou du LLM ne passe
par ``unsafe_allow_html`` ni ``st.html``. Les seuls ``st.html`` de ce module
contiennent du balisage statique écrit ici : squelettes de chargement, et les
compteurs et anneaux de ``design/markup.py`` (entiers et libellés du code).

Animations : les conteneurs reçoivent une clé ``fw-*`` ; ``design/styles.css``
cible ces classes stables (``.st-key-fw-*``).
"""

from __future__ import annotations

import re

import streamlit as st

from fridgewise_ui.design.markup import CountTone, count_html, ring_html
from fridgewise_ui.design.tokens import (
    LOCATIONS,
    expiry_detail,
    expiry_style,
    format_quantity,
)
from fridgewise_ui.navigation import get_spec
from fridgewise_ui.recipes import generation_hint, provider_label
from fridgewise_ui.text import GAP, escape_md, spaced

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
):
    """Carte d'un aliment. Les noms de paramètres suivent le contrat du backend.

    ``uid`` identifie la carte de façon unique sur la page (id de l'aliment).
    Renvoie le conteneur de la carte pour y ajouter des actions (``with carte:``).
    """
    style = expiry_style(expiry_status)
    status_key = expiry_status if expiry_status in {"expired", "expiring_soon", "ok"} else "unknown"
    card = st.container(border=True, key=f"fw-card-{status_key}-{_safe_key(uid)}", gap="xsmall")
    with card:
        row = st.container(horizontal=True, vertical_alignment="center", gap="medium", wrap=False)
        with row:
            st.html(
                ring_html(expiry_status, days_until_expiry, expiry_is_estimated), width="content"
            )
            info = st.container(gap="xxsmall")
        with info:
            top = st.container(horizontal=True, vertical_alignment="center", gap="small")
            top.markdown(f"**{escape_md(name)}**")
            top.space("stretch")
            with top:
                st.badge(style.label, icon=style.icon, color=style.color)
            st.markdown(f"### {format_quantity(quantity, unit)}")

        details = []
        if location in LOCATIONS:
            label, icon = LOCATIONS[location]
            details.append(f"{icon} {label}")
        if category:
            details.append(escape_md(category))
        details.append(f":material/event: {expiry_detail(days_until_expiry, expiry_is_estimated)}")
        st.caption(spaced(details))
    return card


def stat_tile(
    label: str, value: int, *, icon: str, tone: CountTone = "plain", help: str | None = None
) -> None:
    """Tuile de statistique : libellé, puis nombre qui défile jusqu'à sa valeur."""
    with st.container(key=f"fw-stat-{_safe_key(label)}", gap="xxsmall"):
        st.markdown(f":gray[{icon} {escape_md(label)}]", help=help)
        st.html(count_html(value, tone, label))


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
        st.caption(f":green[:material/cloud_done:] Backend connecté{GAP}`{label}`")
    else:
        st.caption(f":red[:material/cloud_off:] Backend injoignable{GAP}`{label}`")


def show_api_error(error) -> None:
    """Affiche une ``ApiError`` : message du backend, puis le détail par champ."""
    st.error(escape_md(error.message), icon=":material/error:")
    for detail in error.details[:5]:
        st.caption(f"• {escape_md(detail.message)}")
    if error.retryable:
        st.caption("Vous pouvez réessayer dans un instant.")


def handle_api_error(error) -> None:
    """Point unique de traitement des erreurs d'API dans les vues.

    Session expirée ou invalide : on vide la session et on relance le routage,
    qui renvoie à la connexion avec un message. Sinon : affichage de l'erreur.
    """
    if error.requires_login:
        from fridgewise_ui.state import clear_session, set_flash

        clear_session()
        set_flash("warning", "Votre session a expiré. Reconnectez-vous pour continuer.")
        st.rerun()
    show_api_error(error)


def show_generation_error(error) -> None:
    """Erreur d'une génération : message du backend, conseil selon le code, lien utile.

    Jamais « Réessayer dans un instant » (F9) : après un délai dépassé ou une coupure,
    le backend a pu enregistrer une recette, et un nouvel essai en créerait une autre.
    """
    if error.requires_login:
        handle_api_error(error)
        return
    st.error(escape_md(error.message), icon=":material/error:")
    hint = generation_hint(error.code)
    if hint:
        st.caption(f":material/lightbulb: {escape_md(hint)}")
    if error.code in {"empty_inventory", "generation_failed"}:
        st.page_link("views/inventory.py", label="Voir mon inventaire",
                     icon=":material/inventory_2:")  # fmt: skip


def generation_note(info) -> None:
    """Origine de la réponse, sans la trace des tentatives (technique, contrat §1)."""
    st.caption(f":material/smart_toy: {escape_md(provider_label(info))}")


_FLASH_ICONS = {
    "success": ":material/check_circle:",
    "warning": ":material/warning:",
    "info": ":material/info:",
}


def show_flash() -> None:
    """Affiche (une seule fois) le message laissé par l'écran précédent."""
    from fridgewise_ui.state import pop_flash

    flash = pop_flash()
    if flash is None:
        return
    level, message = flash
    display = {"success": st.success, "warning": st.warning}.get(level, st.info)
    display(escape_md(message), icon=_FLASH_ICONS.get(level, _FLASH_ICONS["info"]))


def auth_hero(title: str, subtitle: str) -> None:
    """Bandeau animé des écrans de connexion et d'inscription."""
    from fridgewise_ui.design.theme import LOGO_MARK_PATH

    with st.container(key="fw-hero", gap="small"):
        with st.container(key="fw-hero-mark", width=64):
            st.image(str(LOGO_MARK_PATH), width=64)
        st.title(title)
        st.markdown(f":gray[{subtitle}]")


def user_badge() -> None:
    """Compte connecté, en bas de la barre latérale."""
    from fridgewise_ui.state import get_auth

    auth = get_auth()
    if auth is not None and auth.user.email:
        st.caption(f":material/account_circle: {escape_md(auth.user.email)}")
