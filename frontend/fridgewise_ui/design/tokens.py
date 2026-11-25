"""Jetons de design indépendants de Streamlit (testables unitairement).

Les valeurs de statut reprennent exactement le contrat du backend
(``expiry_status`` : ``expired``, ``expiring_soon``, ``ok``, ``unknown``).
Le seuil « bientôt » (3 jours) est calculé par le backend, pas ici.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BadgeColor = Literal["red", "orange", "yellow", "blue", "green", "violet", "gray", "primary"]


@dataclass(frozen=True, slots=True)
class StatusStyle:
    """Présentation d'un statut : toujours icône + texte + couleur (WCAG 1.4.1)."""

    label: str
    icon: str
    color: BadgeColor


EXPIRY_STYLES: dict[str, StatusStyle] = {
    "expired": StatusStyle("Expiré", ":material/error:", "red"),
    "expiring_soon": StatusStyle("Bientôt", ":material/schedule:", "orange"),
    "ok": StatusStyle("Frais", ":material/check_circle:", "green"),
    "unknown": StatusStyle("Date inconnue", ":material/help:", "gray"),
}

# Ordre d'affichage : le plus urgent d'abord.
EXPIRY_ORDER: tuple[str, ...] = ("expired", "expiring_soon", "ok", "unknown")


def expiry_style(status: str | None) -> StatusStyle:
    """Statut inconnu ou absent → style « Date inconnue » (jamais d'exception à l'écran)."""
    return EXPIRY_STYLES.get(status or "unknown", EXPIRY_STYLES["unknown"])


def expiry_detail(days_until_expiry: int | None, estimated: bool) -> str:
    """Phrase courte sous le badge, ex. « dans 2 jours · estimée »."""
    if days_until_expiry is None:
        text = "aucune date"
    elif days_until_expiry < -1:
        text = f"depuis {-days_until_expiry} jours"
    elif days_until_expiry == -1:
        text = "depuis hier"
    elif days_until_expiry == 0:
        text = "aujourd'hui"
    elif days_until_expiry == 1:
        text = "demain"
    else:
        text = f"dans {days_until_expiry} jours"
    return f"{text} · estimée" if estimated and days_until_expiry is not None else text


LOCATIONS: dict[str, tuple[str, str]] = {
    # valeur API : (libellé, icône)
    "fridge": ("Frigo", ":material/kitchen:"),
    "freezer": ("Congélateur", ":material/ac_unit:"),
    "pantry": ("Garde-manger", ":material/shelves:"),
}

UNIT_LABELS: dict[str, str] = {"g": "g", "ml": "ml", "unit": "u."}


def format_quantity(quantity: float, unit: str) -> str:
    """1500 g → « 1,5 kg » ; 750 ml → « 750 ml » ; 3 unit → « 3 u. »."""
    if unit == "g" and quantity >= 1000:
        value, label = quantity / 1000, "kg"
    elif unit == "ml" and quantity >= 1000:
        value, label = quantity / 1000, "l"
    else:
        value, label = quantity, UNIT_LABELS.get(unit, unit)
    number = f"{value:.1f}".rstrip("0").rstrip(".") if value % 1 else f"{int(value)}"
    return f"{number.replace('.', ',')} {label}"
