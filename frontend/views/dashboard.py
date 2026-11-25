"""Écran : Tableau de bord. Contenu livré par une pièce ultérieure du plan."""

from fridgewise_ui.components import page_header, placeholder

page_header("dashboard.py")
placeholder(
    "dashboard.py",
    (
        "Suggestion de repas selon l'heure (déjeuner, dîner, collation) et aliments à "
        "consommer en priorité."
    ),
)
