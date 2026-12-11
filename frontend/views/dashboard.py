"""Écran : Tableau de bord.

Salutation selon l'heure, suggestion de repas (``POST /recipes/suggestion``),
compteurs, aliments à consommer en priorité, raccourcis.

La suggestion vit dans un fragment isolé : une panne n'affecte pas le reste. Elle
n'est demandée qu'au clic (chaque appel enregistre une recette), gardée dans la
session et titrée d'après le ``meal_type`` renvoyé par le backend.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import (
    empty_state,
    food_card,
    handle_api_error,
    show_generation_error,
    stat_tile,
)
from fridgewise_ui.contracts import SuggestionRequest
from fridgewise_ui.dashboard import greeting_name, meal_moment, priority_items, unique_names
from fridgewise_ui.inventory import summarize
from fridgewise_ui.recipes import MEAL_LABELS
from fridgewise_ui.shopping import split
from fridgewise_ui.state import get_auth
from fridgewise_ui.text import escape_md, spaced

DEFAULT_TZ = "America/Toronto"


def _local_now() -> datetime:
    """Heure du navigateur de l'utilisateur (repli : fuseau du projet)."""
    try:
        return datetime.now(ZoneInfo(st.context.timezone or DEFAULT_TZ))
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now(ZoneInfo(DEFAULT_TZ))


SUGGESTION_ERROR = "fw-suggestion-error"


def _ask_suggestion() -> None:
    """Nouvelle suggestion ; l'ancienne, si elle existe, est écartée après succès."""
    previous = st.session_state.get(state.SUGGESTION)
    api = get_api()
    try:
        result = api.suggest_recipe(SuggestionRequest())
    except ApiError as error:
        st.session_state[SUGGESTION_ERROR] = error
        return
    st.session_state.pop(SUGGESTION_ERROR, None)
    st.session_state[state.SUGGESTION] = result
    if previous is not None:
        try:  # ne pas accumuler de recettes proposées ; 409 = déjà préparée ou écartée
            api.discard_recipe(previous.recipe.id)
        except ApiError:
            pass


@st.fragment
def suggestion_card(urgent_names: list[str]) -> None:
    """Carte isolée : ses clics ne réexécutent qu'elle, et sa panne reste locale."""
    with st.container(border=True, key="fw-card-suggestion"):
        suggestion = st.session_state.get(state.SUGGESTION)
        error = st.session_state.get(SUGGESTION_ERROR)
        if suggestion is None:
            st.markdown("#### :material/restaurant: Que manger maintenant ?")
            if urgent_names:
                st.write(
                    "Une recette adaptée à l'heure, qui utilise en priorité ce qui expire : "
                    f"{escape_md(', '.join(urgent_names))}."
                )
            else:
                st.write("Une recette adaptée à l'heure, à partir de votre inventaire.")
        else:
            recipe = suggestion.recipe
            meal = MEAL_LABELS.get(suggestion.meal_type or "", "repas")
            st.caption(f"IDÉE DE {meal.upper()}")
            st.markdown(f"#### {escape_md(recipe.title)}")
            if recipe.justification:
                st.markdown(f":gray[{escape_md(recipe.justification)}]")
            details = [f"{len(recipe.ingredients)} ingrédient(s)"]
            if recipe.prep_minutes:
                details.insert(0, f"{recipe.prep_minutes} min")
            st.caption(escape_md(spaced(details)))
        if error is not None:
            st.warning("Suggestion indisponible pour le moment.", icon=":material/cloud_off:")
            show_generation_error(error)

        actions = st.container(horizontal=True, gap="small")
        if suggestion is not None:
            if actions.button("Voir la recette", type="primary", icon=":material/menu_book:",
                              key="fw-suggestion-open"):  # fmt: skip
                state.open_recipe(suggestion.recipe.id, suggestion.generation)
                st.switch_page("views/recipe.py")
            actions.button("Autre suggestion", icon=":material/refresh:",
                           on_click=_ask_suggestion, key="fw-suggestion-again")  # fmt: skip
        elif error is None or error.code not in {"timeout", "network_error"}:
            # après un délai dépassé, pas de nouvel essai proposé (F9)
            label = "Réessayer" if error is not None else "Me proposer une idée"
            actions.button(label, type="primary", icon=":material/auto_awesome:",
                           on_click=_ask_suggestion, key="fw-suggestion-ask")  # fmt: skip


api = get_api()
try:
    items = api.list_inventory()
    profile = api.get_profile()
    to_buy, _ = split(api.list_shopping(include_checked=False))
except ApiError as error:
    handle_api_error(error)
    st.stop()

auth = get_auth()
moment = meal_moment(_local_now())
name = greeting_name(profile.display_name, auth.user.email if auth else None)

with st.container(key="fw-header", gap="xxsmall"):
    st.caption("TABLEAU DE BORD")
    # espace insécable avant « ! » (typographie française : jamais seul en début de ligne)
    st.title(f"{moment.greeting}{', ' + escape_md(name) if name else ''}\u00a0!")
    st.markdown(f":gray[C'est l'heure {moment.phrase}.]")

if not items:
    empty_state(
        "Bienvenue dans FridgeWise",
        "Commencez par ajouter quelques aliments : une photo de reçu suffit.",
        icon=":material/waving_hand:",
    )
    st.page_link("views/add_items.py", label="Ajouter des aliments", icon=":material/add_a_photo:")
    st.stop()

urgent = priority_items(items)

suggestion_card(unique_names(items))

summary = summarize(items)
stats = st.grid("auto", min_column_width=150, key="fw-grid-dashboard-stats")
with stats:
    stat_tile("En stock", summary.total, icon=":material/inventory_2:")
    stat_tile("Bientôt périmés", summary.expiring_soon, icon=":material/schedule:", tone="warn")
    stat_tile("Expirés", summary.expired, icon=":material/error:", tone="alert")
    stat_tile("À acheter", len(to_buy), icon=":material/shopping_cart:", tone="accent")

st.subheader("À consommer en priorité")
if urgent:
    grid = st.grid("auto", min_column_width=240, key="fw-grid-dashboard-urgent")
    for item in urgent:
        with grid:
            food_card(
                uid=f"dash-{item.id}",
                name=item.name,
                quantity=item.quantity,
                unit=item.unit,
                expiry_status=item.expiry_status,
                days_until_expiry=item.days_until_expiry,
                expiry_is_estimated=item.expiry_is_estimated,
                category=item.category_label,
            )
    st.page_link(
        "views/inventory.py", label="Voir tout l'inventaire", icon=":material/arrow_forward:"
    )
else:
    st.success(
        "Rien ne presse : aucun aliment ne périme dans les 3 prochains jours.",
        icon=":material/check_circle:",
    )

st.subheader("Raccourcis")
shortcuts = st.container(horizontal=True, gap="small")
with shortcuts:
    st.page_link("views/add_items.py", label="Scanner un reçu", icon=":material/photo_camera:")
    st.page_link("views/inventory.py", label="Mon inventaire", icon=":material/kitchen:")
    st.page_link(
        "views/shopping_list.py", label="Liste d'épicerie", icon=":material/shopping_cart:"
    )
