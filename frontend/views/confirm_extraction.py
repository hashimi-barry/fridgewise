"""Écran : Confirmer les produits extraits (``POST /api/v1/inventory/batch``).

Chaque ligne est modifiable ; les produits à vérifier sont en tête. Rien
n'est enregistré sans clic sur « Enregistrer ». Les lignes corrigées sont
revalidées avant l'envoi (le champ ``confidence`` n'est jamais transmis).
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from fridgewise_ui import reference, state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import handle_api_error, page_header, show_api_error
from fridgewise_ui.contracts import ExtractionResult
from fridgewise_ui.extraction import (
    ALLOWED_UNITS,
    COLUMNS,
    count_to_review,
    keep_user_dates,
    rows_to_creates,
    to_rows,
)
from fridgewise_ui.inventory import UNIT_LABELS
from fridgewise_ui.text import escape_md

EDITOR = "fw-confirm-editor"
UNIT_NAMES = {**UNIT_LABELS, "kg": "kg", "l": "l"}

page_header(
    "confirm_extraction.py",
    subtitle="L'IA a lu votre image. Vérifiez et corrigez avant d'enregistrer.",
)

result = st.session_state.get(state.PENDING_EXTRACTION)
if not isinstance(result, ExtractionResult):
    st.info("Aucune analyse en attente.", icon=":material/info:")
    st.page_link("views/add_items.py", label="Analyser une image", icon=":material/photo_camera:")
    st.stop()


def _restart() -> None:
    st.session_state[state.PENDING_EXTRACTION] = None


try:
    options = reference.categories()
except ApiError as error:
    handle_api_error(error)
    st.stop()
labels = {c.value: c.label for c in options}
shelf_life = {c.value: c.shelf_life_days for c in options}

rows = to_rows(result, shelf_life, date.today())
to_review = count_to_review(rows)
if to_review:
    st.warning(
        f"{to_review} produit(s) à vérifier : lecture incertaine ou quantité manquante.",
        icon=":material/warning:",
    )
for warning in result.warnings:
    st.caption(f":material/info: {escape_md(warning)}")

if any(row["prefilled"] for row in rows):
    st.caption(
        ":material/event: Sans date imprimée, une date est proposée selon la catégorie "
        "(« Estimée » cochée). Gardez-la, corrigez-la ou effacez-la."
    )

frame = pd.DataFrame(rows, columns=list(COLUMNS))
frame["quantity"] = pd.to_numeric(frame["quantity"], errors="coerce")  # vide plutôt que « None »
frame["expiry_date"] = pd.to_datetime(frame["expiry_date"], errors="coerce")

edited = st.data_editor(
    frame,
    key=EDITOR,
    num_rows="dynamic",
    hide_index=True,
    placeholder="—",
    width="stretch",
    column_config={
        "a_verifier": st.column_config.TextColumn(
            "À vérifier",
            disabled=True,
            width="small",
            help="« quantité » : à compléter · « incertain » : lecture à confirmer",
        ),
        "name": st.column_config.TextColumn("Produit", required=True, max_chars=120),
        "quantity": st.column_config.NumberColumn(
            "Qté", min_value=0.01, format="%g", width="small"
        ),
        "unit": st.column_config.SelectboxColumn(
            "Unité",
            options=list(ALLOWED_UNITS),
            format_func=lambda v: UNIT_NAMES.get(v, ""),
            width="small",
        ),
        "category": st.column_config.SelectboxColumn(
            "Catégorie",
            options=list(labels),
            format_func=lambda v: labels.get(v, ""),
            default="autre",
        ),
        "expiry_date": st.column_config.DateColumn(
            "Péremption", format="YYYY-MM-DD", width="small"
        ),
        "estimated": st.column_config.CheckboxColumn(
            "Estimée",
            help="Cochée : date proposée selon la catégorie. Modifier la date la décoche.",
            width="small",
        ),
    },
)

actions = st.container(horizontal=True, gap="small")
save = actions.button(
    f"Enregistrer {len(edited)} produit(s)",
    type="primary",
    icon=":material/save:",
    key="fw-confirm-save",
)
actions.button(
    "Recommencer", icon=":material/restart_alt:", key="fw-confirm-restart", on_click=_restart
)

if save:
    records = edited.astype(object).where(pd.notna(edited), None).to_dict("records")
    creates, errors = rows_to_creates(keep_user_dates(rows, records))
    if errors:
        for message in errors:
            st.error(message, icon=":material/error:")
        st.stop()
    try:
        saved = get_api().create_items(creates)
    except ApiError as error:
        if error.requires_login:
            handle_api_error(error)
        show_api_error(error)
        st.stop()
    st.session_state[state.PENDING_EXTRACTION] = None
    state.set_flash("success", f"{len(saved)} produit(s) ajouté(s) à votre inventaire.")
    st.switch_page("views/inventory.py")
