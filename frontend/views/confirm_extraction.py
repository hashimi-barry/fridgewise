"""Écran : Confirmer les produits. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("confirm_extraction.py")
placeholder(
    "confirm_extraction.py",
    (
        "Tableau éditable des produits extraits ; les champs incertains sont signalés et "
        "l'utilisateur corrige avant l'enregistrement."
    ),
)
