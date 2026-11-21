"""Écran : Plat ciblé. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("target_dish.py")
placeholder(
    "target_dish.py",
    (
        "Demande d'un plat précis : ingrédients disponibles, manquants obligatoires, "
        "manquants facultatifs avec substituts."
    ),
)
