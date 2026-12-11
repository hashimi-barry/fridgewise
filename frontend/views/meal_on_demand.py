"""Écran : Repas sur demande (``POST /api/v1/recipes/generate``).

L'utilisateur choisit le type de repas et le temps dont il dispose ; le backend
génère une recette avec l'inventaire (aliments urgents en priorité), la vérifie,
puis l'enregistre. Un appel par clic, jamais de nouvel essai automatique.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import (
    empty_state,
    handle_api_error,
    page_header,
    show_generation_error,
)
from fridgewise_ui.dashboard import meal_moment
from fridgewise_ui.recipes import (
    ANY_MEAL,
    MEAL_LABELS,
    NO_LIMIT,
    STATUS_LABELS,
    TIME_CHOICES,
    build_generate,
)
from fridgewise_ui.text import escape_md, spaced


def _local_now() -> datetime:
    try:
        return datetime.now(ZoneInfo(st.context.timezone or "America/Toronto"))
    except (ZoneInfoNotFoundError, ValueError):
        return datetime.now()


page_header(
    "meal_on_demand.py",
    subtitle="Une recette avec ce que vous avez, en commençant par ce qui expire.",
)

api = get_api()
try:
    inventory = api.list_inventory()
    profile = api.get_profile()
except ApiError as error:
    handle_api_error(error)
    st.stop()

if not inventory:
    empty_state(
        "Votre inventaire est vide",
        "Ajoutez quelques aliments : la recette se construit à partir de ce que vous avez.",
        icon=":material/kitchen:",
    )
    st.page_link("views/add_items.py", label="Ajouter des aliments", icon=":material/add_a_photo:")
    st.stop()

urgent = [i.name for i in inventory if i.expiry_status == "expiring_soon"][:3]

with st.container(border=True, key="fw-card-generate"):
    meal = st.segmented_control(
        "Type de repas",
        [*MEAL_LABELS, ANY_MEAL],
        default=meal_moment(_local_now()).value,
        format_func=lambda value: MEAL_LABELS.get(value, "Peu importe"),
        required=True,
        key="fw-meal-type",
    )
    time_label = st.segmented_control(
        "Temps disponible",
        list(TIME_CHOICES),
        default=NO_LIMIT,
        required=True,
        key="fw-meal-time",
    )
    notes = []
    if profile.max_prep_minutes:
        notes.append(f"temps maximal du profil : {profile.max_prep_minutes} min")
    if profile.excluded_ingredients:
        notes.append(f"sans {', '.join(profile.excluded_ingredients[:5])}")
    if profile.dietary_preferences:
        notes.append(", ".join(profile.dietary_preferences[:5]))
    if notes:
        st.caption(f":material/person: Votre profil s'applique : {escape_md(spaced(notes))}")
    if urgent:
        st.caption(f":material/schedule: En priorité : {escape_md(', '.join(urgent))}")
    generate = st.button(
        "Générer une recette",
        type="primary",
        icon=":material/auto_awesome:",
        width="stretch",
        key="fw-generate",
    )

if generate:
    request = build_generate(
        None if meal == ANY_MEAL else meal, TIME_CHOICES.get(time_label or NO_LIMIT)
    )
    with st.status("Le chef consulte votre inventaire…", expanded=False) as status:
        try:
            result = api.generate_recipe(request)
        except ApiError as error:
            status.update(label="Pas de recette cette fois", state="error")
            failure = error
        else:
            failure = None
            status.update(label="Recette prête", state="complete")
    if failure is not None:
        show_generation_error(failure)
    else:
        state.open_recipe(result.recipe.id, result.generation)
        state.set_flash("success", f"Nouvelle recette : « {result.recipe.title} ».")
        st.switch_page("views/recipe.py")

# --- Recettes récentes (pour rouvrir une recette sans en générer une autre) --------------

try:
    recent = api.list_recipes(status="proposed", limit=5)
except ApiError:
    recent = []

if recent:
    st.subheader("Recettes proposées")
    for summary in recent:
        with st.container(border=True, key=f"fw-card-recent-{summary.id}"):
            row = st.container(horizontal=True, vertical_alignment="center", gap="small")
            row.markdown(f"**{escape_md(summary.title)}**")
            row.space("stretch")
            label, color = STATUS_LABELS[summary.status]
            row.badge(label, color=color)
            if row.button(
                "Ouvrir", icon=":material/menu_book:", type="tertiary", key=f"fw-open-{summary.id}"
            ):
                state.open_recipe(summary.id)
                st.switch_page("views/recipe.py")
            details = []
            if summary.prep_minutes:
                details.append(f"{summary.prep_minutes} min")
            details.append(f"{summary.ingredient_count} ingrédient(s)")
            if summary.missing_count:
                details.append(f"{summary.missing_count} à acheter")
            st.caption(escape_md(spaced(details)))
