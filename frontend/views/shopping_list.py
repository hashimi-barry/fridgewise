"""Écran : Liste d'épicerie (``/api/v1/shopping-list``).

Ajout (le backend fusionne les doublons), case à cocher « dans le panier »,
« Acheté » qui transfère l'article dans l'inventaire, suppression, et retrait
des articles cochés.
"""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st
from pydantic import ValidationError

from fridgewise_ui import reference, state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import empty_state, handle_api_error, page_header, show_api_error
from fridgewise_ui.contracts import ShoppingItem, ShoppingItemUpdate
from fridgewise_ui.inventory import UNIT_CHOICES, UNIT_LABELS
from fridgewise_ui.shopping import build_item, build_purchase, describe, split
from fridgewise_ui.text import escape_md

UNIT_VALUES = [value for _, value in UNIT_CHOICES]
MAX_EXPIRY = timedelta(days=5 * 365)


# --- Actions immédiates (rappels) ----------------------------------------------


def _report(error: ApiError) -> None:
    if error.requires_login:
        state.clear_session()
        state.set_flash("warning", "Votre session a expiré. Reconnectez-vous pour continuer.")
    else:
        state.set_flash("warning", error.message)


def _toggle(item: ShoppingItem) -> None:
    try:
        get_api().update_shopping(item.id, ShoppingItemUpdate(is_checked=not item.is_checked))
    except ApiError as error:
        _report(error)


def _delete(item: ShoppingItem) -> None:
    try:
        get_api().delete_shopping(item.id)
    except ApiError as error:
        _report(error)


def _clear_checked() -> None:
    try:
        get_api().delete_checked_shopping()
    except ApiError as error:
        _report(error)
    else:
        state.set_flash("success", "Articles cochés retirés de la liste.")


# --- Fenêtre « Acheté » ------------------------------------------------------------


@st.dialog("Acheté : ranger dans l'inventaire", icon=":material/kitchen:",
           on_dismiss=state.close_dialog)  # fmt: skip
def _purchase_dialog(item: ShoppingItem) -> None:
    st.markdown(f"**{escape_md(item.name)}** sera ajouté à votre inventaire.")
    cats = reference.categories()
    labels = {c.value: c.label for c in cats}
    with st.form(f"fw-purchase-{item.id}", border=False):
        category = st.selectbox(
            "Catégorie", list(labels), index=list(labels).index("autre"),
            format_func=labels.get, key=f"buy-cat-{item.id}",
        )  # fmt: skip
        left, right = st.columns([2, 1])
        quantity = left.number_input(
            "Quantité achetée", min_value=0.01, value=float(item.quantity or 1), step=1.0,
            format="%g", key=f"buy-qty-{item.id}",
        )  # fmt: skip
        unit = right.selectbox(
            "Unité", UNIT_VALUES, index=UNIT_VALUES.index(item.unit or "unit"),
            format_func=UNIT_LABELS.get, key=f"buy-unit-{item.id}",
        )  # fmt: skip
        expiry = st.date_input(
            "Date de péremption (facultatif)", value=None,
            max_value=date.today() + MAX_EXPIRY, format="YYYY-MM-DD", key=f"buy-exp-{item.id}",
        )  # fmt: skip
        submitted = st.form_submit_button("Ranger dans l'inventaire", type="primary",
                                          width="stretch")  # fmt: skip
    if not submitted:
        return
    try:
        bought = get_api().purchase(
            item.id,
            build_purchase(category=category, quantity=quantity, unit=unit, expiry_date=expiry),
        )
    except ApiError as error:
        show_api_error(error)
        return
    state.close_dialog()
    state.set_flash("success", f"« {bought.name} » rangé dans votre inventaire.")
    st.rerun()


# --- Écran ---------------------------------------------------------------------------

page_header("shopping_list.py", subtitle="Ce qu'il vous manque, en un coup d'œil.")

try:
    items = get_api().list_shopping()
except ApiError as error:
    handle_api_error(error)
    st.stop()

with st.form("fw-shopping-add", border=True, clear_on_submit=True):
    row = st.container(horizontal=True, gap="small", vertical_alignment="bottom")
    name = row.text_input("Article", placeholder="Ex. lait", max_chars=120, key="fw-shop-name")
    quantity = row.number_input(
        "Quantité", min_value=0.01, value=None, step=1.0, format="%g",
        placeholder="facultatif", key="fw-shop-qty",
    )  # fmt: skip
    unit = row.selectbox(
        "Unité", UNIT_VALUES, index=UNIT_VALUES.index("unit"), format_func=UNIT_LABELS.get,
        key="fw-shop-unit",
    )  # fmt: skip
    added = st.form_submit_button("Ajouter à la liste", type="primary", icon=":material/add:")

if added:
    if not name.strip():
        st.error("Indiquez le nom de l'article.", icon=":material/error:")
    else:
        try:
            item = get_api().add_shopping(build_item(name, quantity, unit))
        except ValidationError:
            st.error("Vérifiez la quantité saisie.", icon=":material/error:")
        except ApiError as error:
            show_api_error(error)
        else:
            state.set_flash("success", f"« {item.name} » est sur la liste.")
            st.rerun()

opened = st.session_state.get(state.OPEN_DIALOG)
if opened and opened[0] == "purchase":
    target = next((i for i in items if i.id == opened[1]), None)
    if target is None:
        state.close_dialog()
    else:
        _purchase_dialog(target)

if not items:
    empty_state(
        "Votre liste est vide",
        "Ajoutez un article ci-dessus, ou ajoutez les ingrédients manquants d'une recette.",
        icon=":material/shopping_cart:",
    )
    st.stop()

to_buy, in_cart = split(items)


def _row(item: ShoppingItem) -> None:
    with st.container(border=True, key=f"fw-card-shop-{item.id}"):
        line = st.container(horizontal=True, gap="small", vertical_alignment="center")
        line.checkbox(
            escape_md(describe(item)), value=item.is_checked, key=f"shop-check-{item.id}",
            on_change=_toggle, args=(item,),
        )  # fmt: skip
        line.space("stretch")
        line.button(
            "Acheté", icon=":material/kitchen:", type="tertiary", key=f"shop-buy-{item.id}",
            on_click=state.open_dialog, args=("purchase", item.id),
            help="Ranger dans l'inventaire",
        )  # fmt: skip
        line.button(
            "Retirer", icon=":material/close:", type="tertiary", key=f"shop-del-{item.id}",
            on_click=_delete, args=(item,), help="Retirer de la liste",
        )  # fmt: skip
        if item.recipe_id:
            st.caption(":material/menu_book: Pour une recette")


st.subheader(f"À acheter ({len(to_buy)})")
if to_buy:
    for item in to_buy:
        _row(item)
else:
    st.caption("Tout est dans le panier.")

if in_cart:
    head = st.container(horizontal=True, vertical_alignment="center")
    head.subheader(f"Dans le panier ({len(in_cart)})")
    head.space("stretch")
    head.button(
        "Retirer les articles cochés", icon=":material/delete_sweep:", type="tertiary",
        on_click=_clear_checked,
    )  # fmt: skip
    for item in in_cart:
        _row(item)
