"""Écran : Confirmer les produits extraits (``POST /api/v1/inventory/batch``).

Chaque ligne est modifiable ; les produits à vérifier sont en tête. Rien
n'est enregistré sans clic sur « Enregistrer ». Les lignes corrigées sont
revalidées avant l'envoi (le champ ``confidence`` n'est jamais transmis).

Un produit répété sur le reçu est signalé, et « Fusionner les doublons » additionne ses
quantités (le tableau est alors reconstruit, d'où la clé de l'éditeur qui change). Une ligne
dont on ne veut pas se retire en cochant « Retirer ».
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
    count_to_save,
    describe_duplicates,
    find_duplicates,
    keep_user_dates,
    merge_rows,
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
    st.session_state[state.CONFIRM_WORK] = None


try:
    options = reference.categories()
except ApiError as error:
    handle_api_error(error)
    st.stop()
labels = {c.value: c.label for c in options}
shelf_life = {c.value: c.shelf_life_days for c in options}

# Lignes de travail : celles de l'analyse au départ, puis celles d'après chaque fusion.
work = st.session_state.get(state.CONFIRM_WORK)
if not isinstance(work, dict) or work.get("result") is not result:
    work = {
        "result": result,
        "rows": to_rows(result, shelf_life, date.today()),
        "version": 0,
        "notice": None,
    }
    st.session_state[state.CONFIRM_WORK] = work
rows = work["rows"]

notice = work.get("notice")
if notice:
    work["notice"] = None
    st.success(notice, icon=":material/check_circle:")

review_box = st.container()  # rempli plus bas, d'après les corrections de l'utilisateur
for warning in result.warnings:
    st.caption(f":material/info: {escape_md(warning)}")

if any(row.get("prefilled") for row in rows):
    st.caption(
        ":material/event: Sans date imprimée, une date est proposée selon la catégorie "
        "(« Estimée » cochée). Gardez-la, corrigez-la ou effacez-la."
    )

duplicates_box = st.container()  # rempli plus bas, une fois les corrections connues

frame = pd.DataFrame(rows, columns=list(COLUMNS))
frame["quantity"] = pd.to_numeric(frame["quantity"], errors="coerce")  # vide plutôt que « None »
frame["expiry_date"] = pd.to_datetime(frame["expiry_date"], errors="coerce")
frame["remove"] = frame["remove"].fillna(False).astype(bool)

edited = st.data_editor(
    frame,
    key=EDITOR if work["version"] == 0 else f"{EDITOR}-{work['version']}",
    num_rows="dynamic",
    hide_index=True,
    placeholder="",
    width="stretch",
    column_config={
        "a_verifier": st.column_config.TextColumn(
            "À vérifier",
            disabled=True,
            width=70,
            help="« quantité » : à compléter, « incertain » : lecture à confirmer",
        ),
        "name": st.column_config.TextColumn("Produit", required=True, max_chars=120, width=130),
        "quantity": st.column_config.NumberColumn("Qté", min_value=0.01, format="%g", width=55),
        "unit": st.column_config.SelectboxColumn(
            "Unité",
            options=list(ALLOWED_UNITS),
            format_func=lambda v: UNIT_NAMES.get(v, ""),
            width=60,
        ),
        "category": st.column_config.SelectboxColumn(
            "Catégorie",
            options=list(labels),
            format_func=lambda v: labels.get(v, ""),
            default="autre",
            width=120,
        ),
        "expiry_date": st.column_config.DateColumn("Péremption", format="YYYY-MM-DD", width=100),
        "estimated": st.column_config.CheckboxColumn(
            "Estimée",
            help="Cochée : date proposée selon la catégorie. Modifier la date la décoche.",
            width=65,
        ),
        "remove": st.column_config.CheckboxColumn(
            "Retirer",
            help="Cochez pour ne pas enregistrer cette ligne.",
            width=65,
            default=False,
        ),
    },
)

# Lignes corrigées. L'index renvoyé par l'éditeur relie chaque ligne à son origine, même si
# l'utilisateur en a supprimé une : sans lui, les dates proposées seraient mal comparées.
records = edited.astype(object).where(pd.notna(edited), None).to_dict("records")
current = keep_user_dates(rows, records, [int(i) for i in edited.index])
for record in current:
    record["remove"] = bool(record.get("remove"))

to_review = count_to_review(current)
if to_review:
    review_box.warning(
        f"{to_review} produit(s) à vérifier : lecture incertaine ou quantité manquante.",
        icon=":material/warning:",
    )

groups = find_duplicates(current)
if groups:
    with duplicates_box, st.container(border=True, key="fw-card-duplicates"):
        count = len(groups)
        st.markdown(
            f"**:material/content_copy: {count} produit(s) en double sur ce reçu.** "
            "Fusionner additionne les quantités et garde la date la plus proche."
        )
        for line in describe_duplicates(current, groups):
            st.caption(escape_md(line))
        if st.button("Fusionner les doublons", icon=":material/merge:", key="fw-confirm-merge"):
            merged, gone = merge_rows(current, groups)
            work["rows"] = [{**row, "prefilled": False} for row in merged]
            work["version"] += 1
            work["notice"] = f"{gone} ligne(s) fusionnée(s) : {len(merged)} produit(s) restent."
            st.rerun()

st.caption(
    ":material/info: Pour ne pas garder un produit, cochez « Retirer ». "
    "Pour en ajouter un, remplissez la dernière ligne vide."
)

to_save = count_to_save(current)
actions = st.container(horizontal=True, gap="small")
save = actions.button(
    f"Enregistrer {to_save} produit(s)",
    type="primary",
    icon=":material/save:",
    key="fw-confirm-save",
    disabled=to_save == 0,
)
actions.button(
    "Recommencer", icon=":material/restart_alt:", key="fw-confirm-restart", on_click=_restart
)

if save:
    creates, errors = rows_to_creates(current)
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
    st.session_state[state.CONFIRM_WORK] = None
    state.set_flash("success", f"{len(saved)} produit(s) ajouté(s) à votre inventaire.")
    st.switch_page("views/inventory.py")
