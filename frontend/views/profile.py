"""Écran : Profil (``GET`` et ``PATCH /api/v1/profile``).

Ces préférences guident la génération de recettes (membre 4). Seuls les
champs modifiés sont envoyés.
"""

from __future__ import annotations

import streamlit as st
from pydantic import ValidationError

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import handle_api_error, page_header, show_api_error
from fridgewise_ui.profile import (
    DIET_SUGGESTIONS,
    EXCLUDED_SUGGESTIONS,
    HOUSEHOLD_MAX,
    HOUSEHOLD_MIN,
    MAX_DIETS,
    MAX_EXCLUDED,
    PREP_MAX,
    PREP_MIN,
    build_profile_update,
)

page_header(
    "profile.py",
    subtitle="Ces informations guident les recettes qu'on vous propose.",
)

try:
    profile = get_api().get_profile()
except ApiError as error:
    handle_api_error(error)
    st.stop()


def _options(suggestions: tuple[str, ...], current: list[str]) -> list[str]:
    """Suggestions + valeurs déjà enregistrées (même saisies librement)."""
    return list(dict.fromkeys([*current, *suggestions]))


with st.form("fw-profile-form", border=True):
    st.subheader("Vous")
    display_name = st.text_input(
        "Prénom ou pseudo",
        value=profile.display_name or "",
        max_chars=80,
        key="fw-profile-name",
    )
    household = st.number_input(
        "Personnes dans le foyer",
        min_value=HOUSEHOLD_MIN,
        max_value=HOUSEHOLD_MAX,
        value=profile.household_size,
        step=1,
        key="fw-profile-household",
        help="Sert à ajuster les portions des recettes.",
    )

    st.subheader("Alimentation")
    diets = st.multiselect(
        "Régimes et préférences",
        _options(DIET_SUGGESTIONS, profile.dietary_preferences),
        default=profile.dietary_preferences,
        accept_new_options=True,
        max_selections=MAX_DIETS,
        placeholder="Choisissez ou tapez une préférence",
        key="fw-profile-diets",
    )
    excluded = st.multiselect(
        "Ingrédients à éviter",
        _options(EXCLUDED_SUGGESTIONS, profile.excluded_ingredients),
        default=profile.excluded_ingredients,
        accept_new_options=True,
        max_selections=MAX_EXCLUDED,
        placeholder="Allergies, aversions…",
        key="fw-profile-excluded",
        help="Les recettes proposées ne les utiliseront pas.",
    )

    st.subheader("Temps en cuisine")
    no_limit = st.checkbox(
        "Pas de limite de temps",
        value=profile.max_prep_minutes is None,
        key="fw-profile-nolimit",
    )
    minutes = st.number_input(
        "Temps de préparation maximal (minutes)",
        min_value=PREP_MIN,
        max_value=PREP_MAX,
        value=profile.max_prep_minutes or 30,
        step=5,
        key="fw-profile-minutes",
        help="Ignoré si « Pas de limite de temps » est coché.",
    )
    submitted = st.form_submit_button(
        "Enregistrer", type="primary", icon=":material/save:", width="stretch"
    )

if submitted:
    try:
        changes = build_profile_update(
            profile,
            display_name=display_name,
            dietary_preferences=diets,
            excluded_ingredients=excluded,
            max_prep_minutes=None if no_limit else int(minutes),
            household_size=int(household),
        )
    except ValidationError:
        st.error("Chaque préférence doit faire entre 1 et 40 caractères.", icon=":material/error:")
        st.stop()
    if changes is None:
        st.info("Aucune modification à enregistrer.", icon=":material/info:")
        st.stop()
    try:
        get_api().update_profile(changes)
    except ApiError as error:
        show_api_error(error)
        st.stop()
    state.set_flash("success", "Profil enregistré.")
    st.rerun()
