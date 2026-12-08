"""Écran : Système de design (mode démo uniquement).

Vitrine des composants avec des données fictives. Sert de référence visuelle
pour l'équipe et de test de non-régression (AppTest l'affiche entièrement).
"""

import streamlit as st

from fridgewise_ui.components import (
    empty_state,
    expiry_badge,
    food_card,
    loading_skeleton,
    page_header,
    stat_tile,
)
from fridgewise_ui.design.tokens import EXPIRY_ORDER

DEMO_ITEMS = [
    {
        "uid": "1",
        "name": "Yogourt grec",
        "quantity": 750,
        "unit": "g",
        "expiry_status": "expired",
        "days_until_expiry": -1,
        "category": "Produits laitiers",
        "location": "fridge",
    },
    {
        "uid": "2",
        "name": "Épinards",
        "quantity": 200,
        "unit": "g",
        "expiry_status": "expiring_soon",
        "days_until_expiry": 1,
        "expiry_is_estimated": True,
        "category": "Légumes",
        "location": "fridge",
    },
    {
        "uid": "3",
        "name": "Poitrines de poulet",
        "quantity": 1200,
        "unit": "g",
        "expiry_status": "expiring_soon",
        "days_until_expiry": 3,
        "category": "Viandes",
        "location": "fridge",
    },
    {
        "uid": "4",
        "name": "Lait 2 %",
        "quantity": 2000,
        "unit": "ml",
        "expiry_status": "ok",
        "days_until_expiry": 8,
        "category": "Produits laitiers",
        "location": "fridge",
    },
    {
        "uid": "5",
        "name": "Petits pois",
        "quantity": 500,
        "unit": "g",
        "expiry_status": "ok",
        "days_until_expiry": 120,
        "expiry_is_estimated": True,
        "category": "Surgelés",
        "location": "freezer",
    },
    {
        "uid": "6",
        "name": "Riz basmati",
        "quantity": 1,
        "unit": "unit",
        "expiry_status": "unknown",
        "days_until_expiry": None,
        "category": "Céréales",
        "location": "pantry",
    },
]

page_header(
    "design_gallery.py",
    subtitle="Composants partagés de l'interface, avec des données fictives.",
    eyebrow="Mode démo",
)

# --- Typographie ---------------------------------------------------------------
st.header("Typographie")
with st.container(border=True, key="fw-card-typo"):
    st.markdown("# Sora pour les titres")
    st.markdown("### Manrope pour le texte courant")
    st.write("Corps de texte : lisible, sobre, pensé pour un usage rapide au quotidien.")
    st.caption("Légende et informations secondaires.")

# --- Statistiques -----------------------------------------------------------------
st.header("Tuiles de statistiques")
stats = st.grid("auto", min_column_width=150, key="fw-grid-stats")
with stats:
    stat_tile("En stock", 24, icon=":material/inventory_2:")
    stat_tile("Expirent bientôt", 3, icon=":material/schedule:", tone="warn")
    stat_tile("Expirés", 1, icon=":material/error:", tone="alert")
    stat_tile("Repas cuisinés", 5, icon=":material/restaurant:")

# --- Statuts de péremption ---------------------------------------------------------
st.header("Statuts de péremption")
st.caption("Valeurs calculées par le backend (`expiry_status`), seuil « bientôt » : 3 jours.")
badges = st.container(horizontal=True, gap="small")
with badges:
    for status in EXPIRY_ORDER:
        expiry_badge(status)

# --- Cartes d'aliments ---------------------------------------------------------------
st.header("Cartes d'aliments")
cards = st.grid("auto", min_column_width=240, key="fw-grid-food")
with cards:
    for item in DEMO_ITEMS:
        food_card(**item)

# --- Actions ------------------------------------------------------------------------
st.header("Boutons")
actions = st.container(horizontal=True, gap="small")
actions.button("Action principale", type="primary", icon=":material/add:")
actions.button("Secondaire", icon=":material/edit:")
actions.button("Tertiaire", type="tertiary")

# --- Messages -------------------------------------------------------------------------
st.header("Messages")
st.success("3 produits ajoutés à votre inventaire.", icon=":material/check_circle:")
st.warning("2 champs à vérifier avant l'enregistrement.", icon=":material/warning:")
st.error("Service IA indisponible. Réessayez dans un instant.", icon=":material/cloud_off:")

# --- États ------------------------------------------------------------------------------
st.header("États")
left, right = st.columns(2)
with left:
    empty_state(
        "Votre frigo est vide",
        "Ajoutez vos premiers aliments en photographiant un reçu.",
    )
with right:
    st.caption("Chargement (appel au LLM)")
    loading_skeleton(cards=1)
