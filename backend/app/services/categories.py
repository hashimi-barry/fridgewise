"""Catégories d'aliments : liste fermée (décision d'équipe du 24 novembre).

La base stocke la valeur courte (`produits_laitiers`) ; l'API accepte aussi le
libellé et quelques variantes (« Produits laitiers », « produit laitier »), sans
tenir compte des majuscules ni des accents. Pratique pour la sortie d'un LLM.

Toute modification de cette liste demande aussi une migration (type
public.food_category, voir database/migrations/0004_food_categories.sql).
"""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum


class Category(StrEnum):
    fruits = "fruits"
    legumes = "legumes"
    viandes = "viandes"
    poissons = "poissons"
    produits_laitiers = "produits_laitiers"
    oeufs = "oeufs"
    boulangerie = "boulangerie"
    epicerie_seche = "epicerie_seche"
    conserves = "conserves"
    surgeles = "surgeles"
    condiments = "condiments"
    boissons = "boissons"
    collations = "collations"
    autre = "autre"


LABELS: dict[Category, str] = {
    Category.fruits: "Fruits",
    Category.legumes: "Légumes",
    Category.viandes: "Viandes et volailles",
    Category.poissons: "Poissons et fruits de mer",
    Category.produits_laitiers: "Produits laitiers",
    Category.oeufs: "Œufs",
    Category.boulangerie: "Boulangerie",
    Category.epicerie_seche: "Épicerie sèche",
    Category.conserves: "Conserves",
    Category.surgeles: "Surgelés",
    Category.condiments: "Condiments et sauces",
    Category.boissons: "Boissons",
    Category.collations: "Collations",
    Category.autre: "Autre",
}

# Variantes acceptées en plus de la valeur et du libellé (forme normalisée)
_EXTRA_ALIASES: dict[str, Category] = {
    "fruit": Category.fruits,
    "legume": Category.legumes,
    "viande": Category.viandes, "volaille": Category.viandes, "volailles": Category.viandes,
    "poisson": Category.poissons, "fruits_de_mer": Category.poissons,
    "produit_laitier": Category.produits_laitiers, "laitiers": Category.produits_laitiers,
    "oeuf": Category.oeufs,
    "pain": Category.boulangerie, "pains": Category.boulangerie,
    "epicerie": Category.epicerie_seche,
    "conserve": Category.conserves,
    "surgele": Category.surgeles,
    "condiment": Category.condiments, "sauce": Category.condiments, "sauces": Category.condiments,
    "boisson": Category.boissons,
    "collation": Category.collations, "snack": Category.collations, "snacks": Category.collations,
    "autres": Category.autre,
}


def _key(text: str) -> str:
    text = text.strip().lower().replace("œ", "oe").replace("æ", "ae")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


_ALIASES: dict[str, Category] = {
    **{_key(c.value): c for c in Category},
    **{_key(label): c for c, label in LABELS.items()},
    **_EXTRA_ALIASES,
}


def normalize_category(raw: object) -> Category:
    if isinstance(raw, Category):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("catégorie manquante")
    try:
        return _ALIASES[_key(raw)]
    except KeyError:
        accepted = ", ".join(c.value for c in Category)
        raise ValueError(f"catégorie inconnue « {raw} » (acceptées : {accepted})") from None
