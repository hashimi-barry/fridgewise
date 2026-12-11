"""Écran : Ajouter des aliments (photo, fichier ou saisie manuelle).

La photo est vérifiée (taille, contenu réel) avant l'envoi à
``POST /api/v1/ai/extract`` (membre 3). Le résultat n'est jamais enregistré
directement : il passe par l'écran de confirmation.
"""

from __future__ import annotations

import streamlit as st

from fridgewise_ui import state
from fridgewise_ui.api import ApiError, get_api
from fridgewise_ui.components import handle_api_error, page_header, show_api_error
from fridgewise_ui.extraction import prepare_image

page_header(
    "add_items.py",
    subtitle="Photographiez un reçu ou un emballage : vous vérifiez avant d'enregistrer.",
)

source = st.segmented_control(
    "Source",
    ["Prendre une photo", "Importer une image"],
    default="Importer une image",
    required=True,
    key="fw-add-source",
)

with st.container(border=True, key="fw-card-capture"):
    st.caption(
        ":material/lightbulb: Reçu à plat, bien éclairé, sans reflet. "
        "JPEG, PNG, WebP ou HEIC (iPhone), 25 Mo au maximum : une photo de plus de 5 Mo "
        "est réduite automatiquement avant l'envoi."
    )
    if source == "Prendre une photo":
        image = st.camera_input("Photo du reçu ou de l'emballage", key="fw-add-camera")
    else:
        image = st.file_uploader(
            "Image du reçu ou de l'emballage",
            type=["jpg", "jpeg", "png", "webp", "heic", "heif"],
            key="fw-add-upload",
        )

analyse = st.button(
    "Analyser l'image",
    type="primary",
    icon=":material/auto_awesome:",
    width="stretch",
    disabled=image is None,
)

st.page_link(
    "views/inventory.py",
    label="Pas de photo ? Ajouter un aliment à la main",
    icon=":material/edit_note:",
)

if analyse and image is not None:
    data = image.getvalue()
    prepared = prepare_image(data)
    if prepared.error:
        st.error(prepared.error, icon=":material/error:")
        st.stop()
    with st.status("Analyse en cours…", expanded=True) as status:
        if prepared.resized:
            status.write("Photo adaptée (réduite ou convertie en JPEG) avant l'envoi…")
        status.write("Envoi de l'image…")
        try:
            result = get_api().extract(prepared.data, prepared.mime)
        except ApiError as error:
            if error.status in {404, 405}:
                status.update(label="Service d'extraction pas encore disponible", state="error")
                st.info(
                    "La lecture automatique des reçus n'est pas encore branchée côté serveur. "
                    "Ajoutez vos aliments à la main en attendant.",
                    icon=":material/construction:",
                )
                st.stop()
            status.update(label="L'analyse a échoué", state="error")
            if error.requires_login:
                handle_api_error(error)
            show_api_error(error)
            st.stop()
        status.write("Lecture terminée, préparation de la vérification…")
        status.update(label=f"{len(result.items)} produit(s) détecté(s)", state="complete")
    if not result.items:
        st.warning(
            "Aucun produit reconnu sur cette image. Essayez une photo plus nette.",
            icon=":material/image_not_supported:",
        )
        st.stop()
    st.session_state[state.PENDING_EXTRACTION] = result
    st.switch_page("views/confirm_extraction.py")
