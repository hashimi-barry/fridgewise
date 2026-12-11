"""Logique de la liste d'épicerie, indépendante de Streamlit (testable)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

from fridgewise_ui.contracts import PurchaseRequest, ShoppingItem, ShoppingItemCreate
from fridgewise_ui.design.tokens import format_quantity
from fridgewise_ui.text import GAP


def split(items: Iterable[ShoppingItem]) -> tuple[list[ShoppingItem], list[ShoppingItem]]:
    """(à acheter, déjà dans le panier), chacun dans l'ordre du backend."""
    items = list(items)
    return [i for i in items if not i.is_checked], [i for i in items if i.is_checked]


def describe(item: ShoppingItem) -> str:
    """« Lait  1,5 l » ou « Sel » quand il n'y a pas de quantité."""
    if item.quantity is None or item.unit is None:
        return item.name
    return f"{item.name}{GAP}{format_quantity(item.quantity, item.unit)}"


def build_item(name: str, quantity: float | None, unit: str | None) -> ShoppingItemCreate:
    """Sans quantité, l'unité est ignorée (« sel » tout court est permis)."""
    if quantity is None:
        return ShoppingItemCreate(name=name.strip())
    return ShoppingItemCreate(name=name.strip(), quantity=quantity, unit=unit or "unit")


def build_purchase(
    *, category: str, quantity: float, unit: str, expiry_date: date | None
) -> PurchaseRequest:
    """Achat confirmé : la quantité achetée part toujours avec son unité."""
    return PurchaseRequest(
        category=category,
        quantity=quantity,
        unit=unit,
        expiry_date=expiry_date,
        expiry_is_estimated=False,
    )
