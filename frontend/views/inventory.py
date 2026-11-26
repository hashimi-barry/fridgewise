"""Écran : Mon inventaire. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("inventory.py")
placeholder(
    "inventory.py",
    (
        "Inventaire filtré par emplacement (frigo, congélateur, garde-manger), trié par "
        "péremption, avec alertes, ajout, modification et consommation partielle."
    ),
)
