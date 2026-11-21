"""Écran : Ajouter des aliments. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("add_items.py")
placeholder(
    "add_items.py",
    (
        "Photo (caméra) ou import d'un reçu ou d'un emballage, envoyé au service "
        "d'extraction ; saisie manuelle toujours possible."
    ),
)
