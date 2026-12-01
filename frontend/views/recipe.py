"""Écran : Recette (``GET /recipes/{id}``, ``/consume``, ``/discard``).

Ingrédients avec le stock disponible, étapes à cocher, « J'ai préparé ce repas »
(récapitulatif des retraits avant confirmation), « Pas cette fois » et ajout des
manquants à la liste d'épicerie. Le bouton de préparation suit ``can_consume``,
calculé par le backend.

En attente du backend (points B1 à B3) : justification de la recette, statut
obligatoire / facultatif des ingrédients et note de 1 à 5.
"""

from __future__ import annotations

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import (
    empty_state,
    generation_trace,
    handle_api_error,
    show_api_error,
)
from fridgewise_ui.contracts import Recipe
from fridgewise_ui.recipes import (
    STATUS_LABELS,
    consumption_preview,
    has_shortage,
    ingredient_lines,
)
from fridgewise_ui.text import escape_md

_STATE_ICONS = {
    "ok": ":green[:material/check_circle:]",
    "short": ":orange[:material/warning:]",
    "missing": ":red[:material/remove_shopping_cart:]",
}


# --- Actions (rappels) ---------------------------------------------------------------


def _report(error: ApiError) -> None:
    if error.requires_login:
        state.clear_session()
        state.set_flash("warning", "Votre session a expiré. Reconnectez-vous pour continuer.")
    else:
        state.set_flash("warning", error.message)


def _discard(recipe: Recipe) -> None:
    try:
        get_api().discard_recipe(recipe.id)
    except ApiError as error:
        _report(error)
    else:
        state.set_flash("info", "Recette écartée. Elle reste dans votre historique.")


def _add_missing(recipe: Recipe) -> None:
    try:
        result = get_api().add_missing_from_recipe(recipe.id)
    except ApiError as error:
        if error.code == "already_added":
            state.set_flash("info", "Les ingrédients de cette recette sont déjà dans la liste.")
        else:
            _report(error)
    else:
        count = len(result.items)
        state.set_flash("success", f"{count} article(s) ajouté(s) à la liste d'épicerie.")


def _close_recipe() -> None:
    st.session_state[state.CURRENT_RECIPE] = None
    st.session_state[state.RECIPE_TRACE] = None


# --- Fenêtre « J'ai préparé ce repas » -----------------------------------------------


@st.dialog("J'ai préparé ce repas", icon=":material/skillet:", on_dismiss=state.close_dialog)
def _consume_dialog(recipe: Recipe) -> None:
    st.markdown("Ces quantités seront retirées de votre inventaire :")
    for line in consumption_preview(recipe):
        st.markdown(
            f"- **{escape_md(line.name)}** : −{escape_md(line.used)} "
            f":gray[({escape_md(line.remaining)})]"
        )
    st.caption("Rien n'est retiré tant que vous n'avez pas confirmé.")
    buttons = st.container(horizontal=True, gap="small")
    confirm = buttons.button("Confirmer", type="primary", icon=":material/check:",
                             key="fw-consume-confirm")  # fmt: skip
    if buttons.button("Annuler", key="fw-consume-cancel"):
        state.close_dialog()
        st.rerun()
    if not confirm:
        return
    try:
        result = get_api().consume_recipe(recipe.id)
    except ApiError as error:
        show_api_error(error)
        return
    state.close_dialog()
    state.set_flash(
        "success", f"Bon appétit ! Inventaire mis à jour ({len(result.consumed)} aliment(s))."
    )
    st.rerun()


# --- Écran ---------------------------------------------------------------------------

recipe_id = st.session_state.get(state.CURRENT_RECIPE)

if not recipe_id:
    with st.container(key="fw-header", gap="xxsmall"):
        st.caption("RECETTE")
        st.title("Aucune recette ouverte")
    empty_state(
        "Choisissez d'abord une recette",
        "Générez un repas avec votre inventaire, ou cherchez un plat précis.",
        icon=":material/menu_book:",
    )
    links = st.container(horizontal=True, gap="small")
    with links:
        st.page_link("views/meal_on_demand.py", label="Repas sur demande",
                     icon=":material/restaurant:")  # fmt: skip
        st.page_link("views/target_dish.py", label="Plat ciblé", icon=":material/search:")
    st.stop()

try:
    recipe = get_api().get_recipe(recipe_id)
except ApiError as error:
    if error.status == 404:
        _close_recipe()
        st.warning("Cette recette n'existe plus.", icon=":material/warning:")
        st.page_link("views/meal_on_demand.py", label="Repas sur demande",
                     icon=":material/restaurant:")  # fmt: skip
    else:
        handle_api_error(error)
    st.stop()

opened = st.session_state.get(state.OPEN_DIALOG)
if opened and opened[0] == "consume":
    if opened[1] == recipe.id and recipe.status == "proposed":
        _consume_dialog(recipe)
    else:
        state.close_dialog()

with st.container(key="fw-header", gap="xxsmall"):
    st.caption("RECETTE · GÉNÉRÉE PAR IA")
    st.title(escape_md(recipe.title))

meta = st.container(horizontal=True, gap="small", vertical_alignment="center")
with meta:
    label, color = STATUS_LABELS[recipe.status]
    st.badge(label, color=color)
    if recipe.prep_minutes:
        st.badge(f"{recipe.prep_minutes} min", icon=":material/timer:", color="gray")
    if recipe.servings:
        st.badge(f"{recipe.servings} portion(s)", icon=":material/group:", color="gray")

if recipe.status == "consumed" and recipe.consumed_at:
    st.success(
        f"Préparée le {recipe.consumed_at.astimezone().strftime('%Y-%m-%d')}.",
        icon=":material/check_circle:",
    )
elif recipe.status == "discarded":
    st.info("Vous avez écarté cette recette.", icon=":material/info:")

left, right = st.columns(2, gap="medium")

with left, st.container(border=True, key="fw-card-ingredients"):
    st.subheader("Ingrédients")
    for line in ingredient_lines(recipe):
        amount = f" — {escape_md(line.amount)}" if line.amount else ""
        st.markdown(
            f"{_STATE_ICONS[line.state]} **{escape_md(line.name)}**{amount}  \n"
            f":gray[{escape_md(line.detail)}]"
        )

with right, st.container(border=True, key="fw-card-steps"):
    st.subheader("Étapes")
    for number, step in enumerate(recipe.instructions, start=1):
        st.checkbox(f"{number}. {escape_md(step)}", key=f"fw-step-{recipe.id}-{number}")

if recipe.status == "proposed":
    actions = st.container(horizontal=True, gap="small", key="fw-recipe-actions")
    actions.button(
        "J'ai préparé ce repas",
        type="primary",
        icon=":material/skillet:",
        disabled=not recipe.can_consume,
        help=None if recipe.can_consume else "Le stock ne suffit plus pour cette recette.",
        on_click=state.open_dialog,
        args=("consume", recipe.id),
        key="fw-recipe-consume",
    )
    if has_shortage(recipe):
        actions.button(
            "Ajouter les manquants à la liste",
            icon=":material/add_shopping_cart:",
            on_click=_add_missing,
            args=(recipe,),
            key="fw-recipe-missing",
        )
    actions.button(
        "Pas cette fois",
        icon=":material/thumb_down:",
        type="tertiary",
        on_click=_discard,
        args=(recipe,),
        key="fw-recipe-discard",
    )
    if not recipe.can_consume:
        st.caption(
            ":material/info: Il manque du stock pour au moins un ingrédient : complétez "
            "votre inventaire ou ajoutez les manquants à la liste."
        )

trace = st.session_state.get(state.RECIPE_TRACE)
if trace and trace[0] == recipe.id:
    generation_trace(trace[1])

st.caption(
    ":material/smart_toy: Recette générée par IA, vérifiée par FridgeWise contre votre "
    "inventaire et votre profil. Vérifiez la cuisson et les allergènes."
)

st.page_link("views/meal_on_demand.py", label="Autre recette", icon=":material/restaurant:")
