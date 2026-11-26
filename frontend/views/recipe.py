"""Écran : Recette. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("recipe.py")
placeholder(
    "recipe.py",
    (
        "Recette avec justification, statut de chaque ingrédient, étapes, confirmation « "
        "J'ai préparé ce repas » et note de 1 à 5."
    ),
)
