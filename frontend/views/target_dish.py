"""Écran : Plat ciblé (``POST /api/v1/recipes/target``).

L'utilisateur nomme un plat ; le backend classe les ingrédients (disponibles,
manquants obligatoires, manquants facultatifs avec substitut). La recette reste
verrouillée tant qu'un obligatoire manque : c'est ``complete``, renvoyé par le
backend, qui décide, jamais un calcul local.

Les manquants s'ajoutent à la liste une seule fois par résultat (un second ajout
additionnerait les quantités côté backend).
"""

from __future__ import annotations

import uuid

import streamlit as st
from pydantic import ValidationError

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import (
    generation_trace,
    handle_api_error,
    page_header,
    show_api_error,
    show_generation_error,
)
from fridgewise_ui.contracts import TargetResponse
from fridgewise_ui.contracts.generation import MAX_DISH_LENGTH
from fridgewise_ui.recipes import (
    NO_LIMIT,
    TIME_CHOICES,
    build_target,
    default_needs,
    describe_line,
    describe_need,
    needs_to_items,
)
from fridgewise_ui.text import escape_md


def _reset() -> None:
    st.session_state[state.TARGET_RESULT] = None


def _lines(title: str, lines, *, icon: str, empty: str, key: str) -> None:
    with st.container(border=True, key=key):
        st.markdown(f"**{icon} {title}** ({len(lines)})")
        if not lines:
            st.caption(empty)
        for line in lines:
            text = f"- {escape_md(describe_line(line))}"
            if line.substitute:
                text += f"  \n  :gray[ou : {escape_md(line.substitute)}]"
            st.markdown(text)


page_header(
    "target_dish.py",
    subtitle="Dites ce qui vous fait envie : on vérifie ce que vous avez déjà.",
)

with st.form("fw-target-form", border=True):
    dish = st.text_input(
        "Plat souhaité",
        placeholder="Ex. pâtes à la crème",
        max_chars=MAX_DISH_LENGTH,
        key="fw-target-dish",
    )
    time_label = st.segmented_control(
        "Temps disponible", list(TIME_CHOICES), default=NO_LIMIT, required=True,
        key="fw-target-time",
    )  # fmt: skip
    submitted = st.form_submit_button(
        "Vérifier mes ingrédients", type="primary", icon=":material/search:", width="stretch"
    )

if submitted:
    try:
        request = build_target(dish, TIME_CHOICES.get(time_label or NO_LIMIT))
    except ValidationError:
        st.error("Indiquez le plat souhaité.", icon=":material/error:")
    else:
        with st.status("Le chef vérifie votre inventaire…", expanded=False) as status:
            try:
                response = get_api().target_dish(request)
            except ApiError as error:
                status.update(label="Pas de réponse cette fois", state="error")
                failure = error
            else:
                failure = None
                status.update(label="Vérification terminée", state="complete")
        if failure is not None:
            _reset()
            show_generation_error(failure)
        else:
            st.session_state[state.TARGET_RESULT] = {
                "dish": request.dish,
                "response": response,
                "added": False,
                "nonce": uuid.uuid4().hex,  # nouvelle sélection d'articles à chaque résultat
            }

saved = st.session_state.get(state.TARGET_RESULT)
if not saved:
    st.stop()

result: TargetResponse = saved["response"]
classification = result.classification

st.subheader(f"« {escape_md(saved['dish'])} »")
if result.complete:
    st.success(
        "Vous avez tout ce qu'il faut. La recette est prête.", icon=":material/check_circle:"
    )
else:
    missing = len(classification.missing_required)
    st.warning(
        f"Il manque {missing} ingrédient(s) obligatoire(s) : la recette sera disponible "
        "quand vous les aurez.",
        icon=":material/lock:",
    )

columns = st.columns(3, gap="small")
with columns[0]:
    _lines(
        "Vous avez",
        classification.available,
        icon=":green[:material/check_circle:]",
        empty="Rien de ce plat dans votre inventaire.",
        key="fw-card-target-available",
    )
with columns[1]:
    _lines(
        "Il manque",
        classification.missing_required,
        icon=":red[:material/error:]",
        empty="Aucun ingrédient obligatoire ne manque.",
        key="fw-card-target-required",
    )
with columns[2]:
    _lines(
        "Facultatif",
        classification.missing_optional,
        icon=":gray[:material/add_circle:]",
        empty="Aucun extra à prévoir.",
        key="fw-card-target-optional",
    )

actions = st.container(horizontal=True, gap="small")
if result.complete and result.recipe is not None:
    if actions.button("Voir la recette", type="primary", icon=":material/menu_book:",
                      key="fw-target-open"):  # fmt: skip
        state.open_recipe(result.recipe.id, result.generation)
        st.switch_page("views/recipe.py")
else:
    actions.button(
        "Voir la recette", icon=":material/lock:", disabled=True, key="fw-target-open",
        help="Verrouillée tant qu'un ingrédient obligatoire manque.",
    )  # fmt: skip
actions.button("Nouvelle recherche", icon=":material/refresh:", type="tertiary",
               on_click=_reset, key="fw-target-reset")  # fmt: skip

# --- Liste d'épicerie ------------------------------------------------------------------

if result.shopping_list:
    with st.container(border=True, key="fw-card-target-shopping"):
        st.markdown("**:material/shopping_cart: Liste d'épicerie**")
        if saved["added"]:
            st.success("Ajouté à votre liste d'épicerie.", icon=":material/check:")
            st.page_link("views/shopping_list.py", label="Voir la liste",
                         icon=":material/arrow_forward:")  # fmt: skip
        elif result.complete and result.recipe is not None:
            st.caption("Les extras facultatifs peuvent être ajoutés à votre liste.")
            if st.button("Ajouter les facultatifs à la liste", icon=":material/add_shopping_cart:",
                         key="fw-target-add"):  # fmt: skip
                try:
                    get_api().add_missing_from_recipe(result.recipe.id)
                except ApiError as error:
                    if error.code != "already_added":
                        show_api_error(error)
                        st.stop()
                saved["added"] = True
                st.rerun()
        else:
            options = list(range(len(result.shopping_list)))
            chosen = st.pills(
                "Articles à ajouter (les obligatoires sont présélectionnés)",
                options,
                selection_mode="multi",
                default=default_needs(result),
                format_func=lambda n: describe_need(result.shopping_list[n]),
                key=f"fw-target-needs-{saved['nonce']}",
            )
            if st.button(f"Ajouter {len(chosen)} article(s) à la liste", type="primary",
                         icon=":material/add_shopping_cart:", disabled=not chosen,
                         key="fw-target-add"):  # fmt: skip
                api = get_api()
                items = needs_to_items(result.shopping_list[n] for n in sorted(chosen))
                for done, item in enumerate(items):
                    try:
                        api.add_shopping(item)
                    except ApiError as error:
                        if done:  # les premiers sont déjà sur la liste : ne pas les rajouter
                            saved["added"] = True
                        handle_api_error(error)
                        st.stop()
                saved["added"] = True
                st.rerun()

generation_trace(result.generation)
