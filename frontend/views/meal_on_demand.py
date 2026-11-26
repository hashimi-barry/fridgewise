"""Écran : Repas sur demande. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("meal_on_demand.py")
placeholder(
    "meal_on_demand.py",
    (
        "Demande d'un repas (type de repas, temps disponible) ; la recette proposée "
        "priorise les aliments proches de la péremption."
    ),
)
