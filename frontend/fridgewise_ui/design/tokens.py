"""Jetons de design indépendants de Streamlit (testables unitairement).

Les valeurs de statut reprennent exactement le contrat du backend
(``expiry_status`` : ``expired``, ``expiring_soon``, ``ok``, ``unknown``).
Le seuil « bientôt » (3 jours) est calculé par le backend, pas ici.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fridgewise_ui.text import GAP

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
    """Phrase courte sous le badge, ex. « dans 2 jours  estimée »."""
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
    return f"{text}{GAP}estimée" if estimated and days_until_expiry is not None else text


# --- Anneau de fraîcheur des cartes d'aliments ---------------------------------

FreshnessTone = Literal["expired", "soon", "ok", "unknown"]


@dataclass(frozen=True, slots=True)
class Freshness:
    """Anneau d'urgence : plus il est plein, plus il faut consommer vite.

    Complète le badge texte et l'icône (jamais la couleur seule, WCAG 1.4.1).
    """

    percent: int
    label: str
    tone: FreshnessTone


_URGENCY_BY_DAY = {0: 95, 1: 85, 2: 65, 3: 45}


def freshness(status: str | None, days_until_expiry: int | None) -> Freshness:
    """« Périmé » plein et rouge, « 1 j » presque plein, « 12 j » presque vide."""
    if status == "expired" or (days_until_expiry is not None and days_until_expiry < 0):
        return Freshness(100, "Périmé", "expired")
    if days_until_expiry is None:
        return Freshness(0, "?", "unknown")
    tone: FreshnessTone = "ok" if status == "ok" else "soon"
    percent = _URGENCY_BY_DAY.get(days_until_expiry, max(8, 45 - (days_until_expiry - 3) * 6))
    label = "Auj." if days_until_expiry == 0 else f"{min(days_until_expiry, 99)} j"
    if days_until_expiry > 99:
        label = "+99j"
    return Freshness(percent, label, tone)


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
