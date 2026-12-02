"""Calcul déterministe de ce qu'il faut acheter pour une recette (fonction pure)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any


def shopping_needs(ingredients: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Ce qui manque pour préparer la recette avec le stock ACTUEL.

    - ingrédient sans lot (`inventory_item_id` null) : toute la quantité ;
    - ingrédient lié à un lot : seulement le manque (demandé - en stock). Si un lot
      sert à plusieurs ingrédients, les quantités demandées sont additionnées ;
    - lot disparu ou d'une autre unité : toute la quantité ;
    - ingrédient facultatif (`optional` vrai) : jamais ajouté, la recette se fait sans
      (décision d'équipe du 2 décembre ; son substitut reste affiché sur l'écran Recette).
    Les besoins de même nom (sans tenir compte de la casse) et même unité sont regroupés.

    Chaque ingrédient porte name, quantity, unit, inventory_item_id,
    stock_quantity et stock_unit (null si pas de lot), et éventuellement optional.
    """
    raw: list[tuple[str, Decimal, str]] = []
    linked: dict[tuple[Any, str], dict[str, Any]] = {}

    for ing in ingredients:
        if ing.get("optional"):
            continue
        quantity, unit = Decimal(ing["quantity"]), str(ing["unit"])
        if ing.get("inventory_item_id") is None:
            raw.append((ing["name"], quantity, unit))
            continue
        key = (ing["inventory_item_id"], unit)
        group = linked.setdefault(key, {"name": ing["name"], "needed": Decimal(0),
                                        "stock": ing.get("stock_quantity"), "stock_unit": ing.get("stock_unit")})
        group["needed"] += quantity

    for (_, unit), g in linked.items():
        if g["stock"] is None or str(g["stock_unit"]) != unit:
            shortfall = g["needed"]
        else:
            shortfall = g["needed"] - Decimal(g["stock"])
        if shortfall > 0:
            raw.append((g["name"], shortfall, unit))

    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for name, quantity, unit in raw:
        key = (name.strip().lower(), unit)
        if key in merged:
            merged[key]["quantity"] += quantity
        else:
            merged[key] = {"name": name.strip(), "quantity": quantity, "unit": unit}
    return list(merged.values())
