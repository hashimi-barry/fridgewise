"""Normalisation des quantités et des unités.

La base ne stocke que trois unités canoniques : g, ml, unit.
Toute quantité qui entre dans le système (formulaire, extraction photo,
recette générée) passe par normalize_quantity() avant d'être enregistrée.
"""

from __future__ import annotations

import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum


class Unit(StrEnum):
    g = "g"
    ml = "ml"
    unit = "unit"


# alias (minuscules, sans accents) -> (unité canonique, facteur multiplicatif)
_ALIASES: dict[str, tuple[Unit, int]] = {
    # masse
    "g": (Unit.g, 1), "gr": (Unit.g, 1), "gramme": (Unit.g, 1), "grammes": (Unit.g, 1),
    "kg": (Unit.g, 1000), "kilo": (Unit.g, 1000), "kilos": (Unit.g, 1000),
    "kilogramme": (Unit.g, 1000), "kilogrammes": (Unit.g, 1000),
    # volume
    "ml": (Unit.ml, 1), "millilitre": (Unit.ml, 1), "millilitres": (Unit.ml, 1),
    "cl": (Unit.ml, 10), "dl": (Unit.ml, 100),
    "l": (Unit.ml, 1000), "litre": (Unit.ml, 1000), "litres": (Unit.ml, 1000),
    # pièces
    "unit": (Unit.unit, 1), "units": (Unit.unit, 1), "u": (Unit.unit, 1),
    "unite": (Unit.unit, 1), "unites": (Unit.unit, 1),
    "piece": (Unit.unit, 1), "pieces": (Unit.unit, 1), "pc": (Unit.unit, 1), "pcs": (Unit.unit, 1),
}

_CENT = Decimal("0.01")
_MAX = Decimal("9999999999.99")  # numeric(12, 2)


def _clean(raw: str) -> str:
    text = unicodedata.normalize("NFKD", raw.strip().lower())
    return "".join(c for c in text if not unicodedata.combining(c)).rstrip(".")


def parse_unit(raw: object) -> tuple[Unit, int]:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("unité manquante")
    try:
        return _ALIASES[_clean(raw)]
    except KeyError:
        accepted = ", ".join(sorted({"g", "kg", "ml", "cl", "l", "unit"}))
        raise ValueError(f"unité inconnue « {raw} » (acceptées : {accepted})") from None


def to_decimal(raw: object) -> Decimal:
    if isinstance(raw, bool):
        raise ValueError("quantité invalide")
    try:
        value = Decimal(str(raw).replace(",", ".").strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"quantité invalide « {raw} »") from None
    if not value.is_finite():
        raise ValueError("quantité invalide")
    return value


def normalize_quantity(quantity: object, unit: object) -> tuple[Decimal, Unit]:
    """Convertit (quantité, unité libre) en (quantité arrondie au centième, unité canonique)."""
    canonical, factor = parse_unit(unit)
    value = (to_decimal(quantity) * factor).quantize(_CENT, rounding=ROUND_HALF_UP)
    if value <= 0:
        raise ValueError("la quantité doit être strictement positive")
    if value > _MAX:
        raise ValueError("quantité trop grande")
    return value, canonical
