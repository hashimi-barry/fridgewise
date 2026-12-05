"""Règles déterministes appliquées par le backend avant d'enregistrer une recette.

« Le service de génération propose ; le backend vérifie et décide. »
Ces fonctions sont pures (aucun accès à la base) : faciles à tester et à réutiliser
par le membre 4 pour valider une recette avant même de l'envoyer.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any
from uuid import UUID

_WORD = re.compile(r"[a-z0-9]+")
# NFKD ne décompose pas les ligatures : sans ceci, « bœuf » donnerait les mots {"b", "uf"}
_LIGATURES = str.maketrans({"œ": "oe", "æ": "ae"})


def _words(text: str) -> set[str]:
    """Mots normalisés : minuscules, ligatures dépliées (œ -> oe), sans accents,
    pluriel simple retiré (arachides -> arachide)."""
    plain = unicodedata.normalize("NFKD", text.lower().translate(_LIGATURES))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    words = set()
    for w in _WORD.findall(plain):
        if len(w) > 3 and w[-1] in "sx":
            w = w[:-1]
        words.add(w)
    return words


def find_excluded_ingredients(names: list[str], excluded: Iterable[str]) -> list[dict[str, Any]]:
    """Ingrédients qui contiennent un terme exclu par l'utilisateur.

    Filet de sécurité, pas une garantie : les synonymes (ex. « cacahuète » pour
    « arachide ») ne sont pas détectés. Le service de génération doit déjà
    respecter excluded_ingredients ; ceci attrape ses oublis.
    """
    terms = [(term, _words(term)) for term in excluded if term.strip()]
    problems = []
    for index, name in enumerate(names):
        name_words = _words(name)
        for term, term_words in terms:
            if term_words and term_words <= name_words:
                problems.append({
                    "field": f"ingredients.{index}.name",
                    "code": "excluded_ingredient",
                    "message": f"« {name} » contient un ingrédient exclu par l'utilisateur (« {term} »)",
                })
                break
    return problems


def check_stock(ingredients: list[Mapping[str, Any]], stock: Mapping[UUID, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Vérifie les ingrédients liés à un lot : le lot existe, l'unité est la même,
    la quantité totale demandée (si un lot sert deux fois) ne dépasse pas le stock.

    `stock` = lots visibles par l'utilisateur (la RLS a déjà filtré les autres),
    indexés par id, avec au moins `quantity` et `unit`.
    """
    problems: list[dict[str, Any]] = []
    needed: dict[UUID, Decimal] = defaultdict(Decimal)
    first_index: dict[UUID, int] = {}

    for index, ing in enumerate(ingredients):
        item_id = ing.get("inventory_item_id")
        if item_id is None:
            continue
        item = stock.get(item_id)
        field = f"ingredients.{index}"
        if item is None:
            problems.append({"field": f"{field}.inventory_item_id", "code": "item_not_found",
                             "message": f"« {ing['name']} » : lot introuvable dans votre inventaire"})
            continue
        if str(item["unit"]) != str(ing["unit"]):
            problems.append({"field": f"{field}.unit", "code": "unit_mismatch",
                             "message": f"« {ing['name']} » : unité {ing['unit']} différente du stock ({item['unit']})"})
            continue
        needed[item_id] += Decimal(ing["quantity"])
        first_index.setdefault(item_id, index)

    for item_id, total in needed.items():
        available = Decimal(stock[item_id]["quantity"])
        if total > available:
            ing = ingredients[first_index[item_id]]
            problems.append({
                "field": f"ingredients.{first_index[item_id]}.quantity",
                "code": "insufficient_stock",
                "message": f"« {ing['name']} » : {total} {ing['unit']} demandés, {available} disponibles",
            })
    return problems


def can_consume(status: str, ingredients: list[Mapping[str, Any]]) -> bool:
    """La consommation réussirait-elle maintenant ? (mêmes règles que consume_recipe en SQL)

    Chaque ingrédient lié doit porter `stock_quantity` et `stock_unit` (null si le lot a disparu).
    `linked_to_stock` vrai avec `inventory_item_id` null : le lot lié à la création a été
    supprimé ou épuisé depuis (B10), la recette n'est plus consommable.
    """
    if status != "proposed":
        return False
    needed: dict[UUID, Decimal] = defaultdict(Decimal)
    available: dict[UUID, Decimal] = {}
    for ing in ingredients:
        item_id = ing.get("inventory_item_id")
        if item_id is None:
            if ing.get("linked_to_stock"):
                return False
            continue
        if ing.get("stock_quantity") is None or str(ing.get("stock_unit")) != str(ing["unit"]):
            return False
        needed[item_id] += Decimal(ing["quantity"])
        available[item_id] = Decimal(ing["stock_quantity"])
    return all(needed[i] <= available[i] for i in needed)
