"""Écran : Mon inventaire (``/api/v1/inventory``, ``/api/v1/categories``).

Liste triée par le backend (péremption la plus proche d'abord), filtres
locaux, et quatre actions : ajouter, modifier, consommer une partie, supprimer.
Toute écriture passe par l'API ; après succès, la page se recharge avec un
message de confirmation.

En attendant le champ « emplacement » côté backend, le filtre principal est
la catégorie.
"""

from __future__ import annotations

from datetime import date, timedelta

import streamlit as st
from pydantic import ValidationError

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, backend_label, get_api
from fridgewise_ui.components import (
    empty_state,
    food_card,
    handle_api_error,
    page_header,
    show_api_error,
    stat_tile,
)
from fridgewise_ui.contracts import CategoryOption, InventoryItem, InventoryItemUpdate
from fridgewise_ui.design.tokens import format_quantity
from fridgewise_ui.inventory import (
    PORTIONS,
    STATUS_FILTERS,
    UNIT_CHOICES,
    UNIT_LABELS,
    build_create,
    build_update,
    filter_items,
    remaining_after,
    summarize,
)
from fridgewise_ui.text import escape_md

MAX_EXPIRY = timedelta(days=5 * 365)  # limite du backend
UNIT_VALUES = [value for _, value in UNIT_CHOICES]


@st.cache_data(ttl=3600, show_spinner=False)
def _categories(_backend: str) -> list[CategoryOption]:
    """Liste fermée, identique pour tous les utilisateurs : sûre à mettre en cache."""
    return get_api().categories()


def _done(message: str) -> None:
    state.close_dialog()
    state.set_flash("success", message)
    st.rerun()


def _cancel() -> None:
    state.close_dialog()
    st.rerun()


def _food_form(prefix: str, categories: list[CategoryOption], item: InventoryItem | None = None):
    """Champs communs à l'ajout et à la modification. Renvoie les valeurs saisies."""
    labels = {c.value: c.label for c in categories}
    values = list(labels)
    name = st.text_input(
        "Nom", value=item.name if item else "", max_chars=120, key=f"{prefix}-name"
    )
    category = st.selectbox(
        "Catégorie",
        values,
        index=values.index(item.category if item else "autre"),
        format_func=labels.get,
        key=f"{prefix}-category",
    )
    left, right = st.columns([2, 1])
    quantity = left.number_input(
        "Quantité",
        min_value=0.01,
        value=float(item.quantity) if item else 1.0,
        step=1.0,
        format="%g",
        key=f"{prefix}-quantity",
    )
    unit = right.selectbox(
        "Unité",
        UNIT_VALUES,
        index=UNIT_VALUES.index(item.unit if item else "unit"),
        format_func=UNIT_LABELS.get,
        key=f"{prefix}-unit",
    )
    expiry = st.date_input(
        "Date de péremption (facultatif)",
        value=item.expiry_date if item else None,
        max_value=date.today() + MAX_EXPIRY,
        format="YYYY-MM-DD",
        key=f"{prefix}-expiry",
        help="Laissez vide si l'emballage n'indique pas de date.",
    )
    return name, category, quantity, unit, expiry


@st.dialog("Ajouter un aliment", icon=":material/add:", on_dismiss=state.close_dialog)
def _add_dialog(categories: list[CategoryOption]) -> None:
    with st.form("fw-add-form", border=False):
        name, category, quantity, unit, expiry = _food_form("add", categories)
        submitted = st.form_submit_button("Ajouter", type="primary", width="stretch")
    if not submitted:
        return
    if not name.strip():
        st.error("Indiquez le nom de l'aliment.")
        return
    try:
        created = get_api().create_item(
            build_create(
                name=name, category=category, quantity=quantity, unit=unit, expiry_date=expiry
            )
        )
    except ValidationError:
        st.error("Vérifiez les informations saisies.")
        return
    except ApiError as error:
        show_api_error(error)
        return
    _done(f"« {created.name} » ajouté à votre inventaire.")


@st.dialog("Modifier l'aliment", icon=":material/edit:", on_dismiss=state.close_dialog)
def _edit_dialog(item: InventoryItem, categories: list[CategoryOption]) -> None:
    with st.form(f"fw-edit-form-{item.id}", border=False):
        name, category, quantity, unit, expiry = _food_form(f"edit-{item.id}", categories, item)
        submitted = st.form_submit_button("Enregistrer", type="primary", width="stretch")
    if not submitted:
        return
    if not name.strip():
        st.error("Le nom ne peut pas être vide.")
        return
    try:
        changes = build_update(
            item, name=name, category=category, quantity=quantity, unit=unit, expiry_date=expiry
        )
    except ValidationError:
        st.error("Vérifiez les informations saisies.")
        return
    if changes is None:
        st.info("Aucune modification.")
        return
    try:
        get_api().update_item(item.id, changes)
    except ApiError as error:
        show_api_error(error)
        return
    _done(f"« {name.strip()} » mis à jour.")


@st.dialog("J'en ai utilisé", icon=":material/restaurant:", on_dismiss=state.close_dialog)
def _consume_dialog(item: InventoryItem) -> None:
    st.markdown(
        f"**{escape_md(item.name)}** · en stock : {format_quantity(item.quantity, item.unit)}"
    )
    portion_label = st.segmented_control(
        "Quelle part avez-vous utilisée ?",
        list(PORTIONS),
        default="La moitié",
        required=True,
        key=f"portion-{item.id}",
    )
    remaining = remaining_after(item.quantity, PORTIONS[portion_label])
    if remaining == 0:
        st.caption("L'aliment sera retiré de l'inventaire.")
    else:
        st.caption(f"Il restera {format_quantity(remaining, item.unit)}.")
    if st.button("Confirmer", type="primary", width="stretch", key=f"consume-ok-{item.id}"):
        try:
            if remaining == 0:
                get_api().delete_item(item.id)
            else:
                get_api().update_item(
                    item.id, InventoryItemUpdate(quantity=remaining, unit=item.unit)
                )
        except ApiError as error:
            show_api_error(error)
            return
        _done(
            f"« {item.name} » terminé et retiré."
            if remaining == 0
            else f"« {item.name} » : il reste {format_quantity(remaining, item.unit)}."
        )


@st.dialog("Supprimer l'aliment ?", icon=":material/delete:", on_dismiss=state.close_dialog)
def _delete_dialog(item: InventoryItem) -> None:
    st.markdown(
        f"**{escape_md(item.name)}** sera retiré de votre inventaire. Cette action est définitive."
    )
    left, right = st.columns(2)
    if left.button("Annuler", width="stretch", key=f"delete-cancel-{item.id}"):
        _cancel()
    if right.button("Supprimer", type="primary", width="stretch", key=f"delete-ok-{item.id}"):
        try:
            get_api().delete_item(item.id)
        except ApiError as error:
            show_api_error(error)
            return
        _done(f"« {item.name} » supprimé.")


def _show_open_dialog(items: list[InventoryItem], categories: list[CategoryOption]) -> None:
    """Affiche la fenêtre mémorisée dans la session (modale : position sans importance)."""
    opened = st.session_state.get(state.OPEN_DIALOG)
    if not opened:
        return
    kind, target = opened
    selected = next((i for i in items if i.id == target), None)
    if kind == "add":
        _add_dialog(categories)
    elif selected is None:
        state.close_dialog()  # l'aliment a disparu entre-temps
    elif kind == "consume":
        _consume_dialog(selected)
    elif kind == "edit":
        _edit_dialog(selected, categories)
    elif kind == "delete":
        _delete_dialog(selected)


# --- Écran -------------------------------------------------------------------

page_header("inventory.py", subtitle="Vos aliments, du plus urgent au plus tranquille.")

try:
    items = get_api().list_inventory()
    categories = _categories(backend_label())
except ApiError as error:
    handle_api_error(error)
    st.stop()

toolbar = st.container(horizontal=True, gap="small", vertical_alignment="center")
toolbar.button(
    "Ajouter un aliment",
    type="primary",
    icon=":material/add:",
    on_click=state.open_dialog,
    args=("add",),
)
with toolbar:
    st.page_link("views/add_items.py", label="Scanner un reçu", icon=":material/photo_camera:")
_show_open_dialog(items, categories)

if not items:
    empty_state(
        "Votre inventaire est vide",
        "Ajoutez un aliment à la main ou photographiez un reçu pour commencer.",
    )
    st.stop()

summary = summarize(items)
stats = st.grid("auto", min_column_width=150, key="fw-grid-inventory-stats")
with stats:
    stat_tile("En stock", summary.total, icon=":material/inventory_2:")
    stat_tile("Bientôt périmés", summary.expiring_soon, icon=":material/schedule:")
    stat_tile("Expirés", summary.expired, icon=":material/error:")

category_labels = {c.value: c.label for c in categories}
filters = st.container(horizontal=True, gap="small", vertical_alignment="bottom")
query = filters.text_input(
    "Rechercher", placeholder="Ex. épinards", key="fw-inv-query", icon=":material/search:"
)
category = filters.selectbox(
    "Catégorie",
    [None, *category_labels],
    format_func=lambda v: "Toutes" if v is None else category_labels[v],
    key="fw-inv-category",
)
status = st.segmented_control(
    "Afficher", list(STATUS_FILTERS), default="Tout", required=True, key="fw-inv-status"
)

visible = filter_items(items, query=query, status=status, category=category)
if not visible:
    st.info("Aucun aliment ne correspond à ces filtres.", icon=":material/filter_alt_off:")
    st.stop()

st.caption(f"{len(visible)} aliment(s) affiché(s) sur {len(items)}")
grid = st.grid("auto", min_column_width=260, key="fw-grid-inventory")
for item in visible:
    with grid:
        card = food_card(
            uid=item.id,
            name=item.name,
            quantity=item.quantity,
            unit=item.unit,
            expiry_status=item.expiry_status,
            days_until_expiry=item.days_until_expiry,
            expiry_is_estimated=item.expiry_is_estimated,
            category=item.category_label,
        )
        with card:
            actions = st.container(horizontal=True, gap="xsmall")
            for label, icon, kind in (
                ("Utilisé", ":material/restaurant:", "consume"),
                ("Modifier", ":material/edit:", "edit"),
                ("Supprimer", ":material/delete:", "delete"),
            ):
                actions.button(
                    label,
                    icon=icon,
                    type="tertiary",
                    key=f"{kind}-btn-{item.id}",
                    on_click=state.open_dialog,
                    args=(kind, item.id),
                )
