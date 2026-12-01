"""Estimation de la date de péremption par catégorie (membre 2).

Utilisée par POST /inventory/batch (produits confirmés après une photo) : un produit
sans date imprimée reçoit une date estimée, marquée `expiry_is_estimated: true`, pour
que la génération puisse quand même le prioriser.

Les durées sont des ESTIMATIONS PRUDENTES, inspirées des durées de conservation
courantes (USDA FoodKeeper) pour un produit acheté récemment et rangé normalement
(frigo pour le frais). Prudent = le bas de la fourchette : mieux vaut un aliment
signalé « périme bientôt » un peu trop tôt que trop tard. Ce ne sont pas des
garanties de sécurité alimentaire ; l'interface doit les présenter comme des estimations,
et l'utilisateur peut toujours corriger la date (PATCH /inventory/{id}).

`None` = pas d'estimation : catégorie trop variée pour qu'un chiffre ait un sens
(« boissons » : jus frais ou boisson gazeuse ; « autre »). La date reste vide.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services.categories import Category
from app.services.dates import today

SHELF_LIFE_DAYS: dict[Category, int | None] = {
    Category.fruits: 5,
    Category.legumes: 5,
    Category.viandes: 2,             # viande et volaille crues, au frigo
    Category.poissons: 2,            # poisson et fruits de mer frais, au frigo
    Category.produits_laitiers: 7,   # lait, yogourt, crème ; les fromages durs tiennent plus
    Category.oeufs: 21,
    Category.boulangerie: 4,
    Category.epicerie_seche: 180,    # pâtes, riz, farine, céréales
    Category.conserves: 365,
    Category.surgeles: 90,
    Category.condiments: 60,
    Category.collations: 60,
    Category.boissons: None,
    Category.autre: None,
}


def estimated_expiry(category: Category, *, on: date | None = None) -> date | None:
    """Date estimée pour un produit de cette catégorie ajouté le jour `on` (aujourd'hui par défaut)."""
    days = SHELF_LIFE_DAYS[category]
    if days is None:
        return None
    return (on or today()) + timedelta(days=days)


def with_estimated_expiry(row: dict[str, Any], *, on: date | None = None) -> dict[str, Any]:
    """Ligne d'inventaire avec une date estimée si elle n'en a pas.

    Une date fournie (imprimée sur l'emballage, ou saisie par l'utilisateur) n'est jamais
    remplacée. Sans estimation possible, la ligne est renvoyée telle quelle.
    """
    if row.get("expiry_date") is not None:
        return row
    estimate = estimated_expiry(Category(row["category"]), on=on)
    if estimate is None:
        return row
    return {**row, "expiry_date": estimate, "expiry_is_estimated": True}
