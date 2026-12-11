"""Logique de l'écran Inventaire, indépendante de Streamlit (testable).

Le tri par péremption et le calcul du statut viennent du backend : ici on ne
fait que filtrer pour l'affichage et préparer les corps de requête.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from fridgewise_ui.contracts import InventoryItem, InventoryItemCreate, InventoryItemUpdate
from fridgewise_ui.text import strip_accents

# Unités proposées dans les formulaires : (libellé, valeur envoyée au backend).
# Le backend convertit kg → g et l → ml.
UNIT_CHOICES: tuple[tuple[str, str], ...] = (
    ("g", "g"),
    ("kg", "kg"),
    ("ml", "ml"),
    ("l", "l"),
    ("unité(s)", "unit"),
)
UNIT_LABELS = {value: label for label, value in UNIT_CHOICES}

STATUS_FILTERS: dict[str, frozenset[str]] = {
    "Tout": frozenset({"expired", "expiring_soon", "ok", "unknown"}),
    "À consommer vite": frozenset({"expired", "expiring_soon"}),
    "Expirés": frozenset({"expired"}),
    "Frais": frozenset({"ok"}),
    "Sans date": frozenset({"unknown"}),
}

# Consommation partielle : libellé → part consommée.
PORTIONS: dict[str, float] = {"Un quart": 0.25, "La moitié": 0.5, "Tout": 1.0}


@dataclass(frozen=True, slots=True)
class Summary:
    total: int
    expiring_soon: int
    expired: int


def summarize(items: Iterable[InventoryItem]) -> Summary:
    items = list(items)
    return Summary(
        total=len(items),
        expiring_soon=sum(i.expiry_status == "expiring_soon" for i in items),
        expired=sum(i.expiry_status == "expired" for i in items),
    )


def filter_items(
    items: Iterable[InventoryItem],
    *,
    query: str = "",
    status: str = "Tout",
    category: str | None = None,
) -> list[InventoryItem]:
    """Filtre sans changer l'ordre du backend (péremption la plus proche d'abord).

    La recherche ignore majuscules et accents : « epinard » trouve « Épinards ».
    """
    wanted = STATUS_FILTERS.get(status, STATUS_FILTERS["Tout"])
    needle = strip_accents(query.strip().lower())
    return [
        item
        for item in items
        if item.expiry_status in wanted
        and (category is None or item.category == category)
        and (not needle or needle in strip_accents(item.name.lower()))
    ]


def remaining_after(quantity: float, portion: float, unit: str | None = None) -> float:
    """Quantité restante après avoir consommé ``portion`` (0 à 1) du lot.

    Des produits comptés à l'unité (œufs, pommes) restent entiers : « la moitié » de 17 œufs
    laisse 9 œufs, pas 8,5. Un produit unique (un pain) peut rester entamé (0,5).
    """
    if not 0 < portion <= 1:
        raise ValueError("La part consommée doit être comprise entre 0 et 1.")
    left = max(0.0, round(quantity * (1 - portion), 2))
    if unit == "unit" and quantity >= 2 and left > 0:
        left = float(min(math.ceil(left - 1e-9), math.ceil(quantity) - 1))
    return left


def build_create(
    *,
    name: str,
    category: str,
    quantity: float,
    unit: str,
    expiry_date: date | None,
) -> InventoryItemCreate:
    """Ajout manuel : une date saisie par l'utilisateur n'est jamais « estimée »."""
    return InventoryItemCreate(
        name=name.strip(),
        category=category,
        quantity=quantity,
        unit=unit,
        expiry_date=expiry_date,
        expiry_is_estimated=False,
        source="manual",
    )


def build_update(
    item: InventoryItem,
    *,
    name: str,
    category: str,
    quantity: float,
    unit: str,
    expiry_date: date | None,
) -> InventoryItemUpdate | None:
    """PATCH avec seulement les champs modifiés ; ``None`` si rien n'a changé.

    - La quantité part toujours avec son unité (règle du backend).
    - Une date modifiée à la main n'est plus une estimation.
    """
    changes: dict = {}
    if name.strip() != item.name:
        changes["name"] = name.strip()
    if category != item.category:
        changes["category"] = category
    if unit != item.unit or abs(quantity - item.quantity) > 1e-9:
        changes["quantity"] = quantity
        changes["unit"] = unit
    if expiry_date != item.expiry_date:
        changes["expiry_date"] = expiry_date
        changes["expiry_is_estimated"] = False
    return InventoryItemUpdate(**changes) if changes else None
