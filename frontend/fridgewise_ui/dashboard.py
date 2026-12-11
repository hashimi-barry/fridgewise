"""Logique du tableau de bord, indépendante de Streamlit (testable).

Les moments de repas reprennent les valeurs du service de génération du
membre 4 (usage québécois : déjeuner le matin, dîner le midi, souper le soir).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from fridgewise_ui.contracts import InventoryItem


@dataclass(frozen=True, slots=True)
class MealMoment:
    value: str  # valeur MealType du backend : dejeuner, diner, souper, collation
    label: str
    greeting: str

    @property
    def phrase(self) -> str:
        """« du souper », mais « de la collation » : le mot est féminin."""
        return "de la collation" if self.value == "collation" else f"du {self.label}"


# (heure de début incluse, heure de fin exclue, moment)
_SCHEDULE: tuple[tuple[int, int, MealMoment], ...] = (
    (5, 11, MealMoment("dejeuner", "déjeuner", "Bonjour")),
    (11, 15, MealMoment("diner", "dîner", "Bonjour")),
    (15, 17, MealMoment("collation", "collation", "Bon après-midi")),
    (17, 21, MealMoment("souper", "souper", "Bonsoir")),
)
_LATE = MealMoment("collation", "collation", "Bonsoir")


def meal_moment(now: datetime) -> MealMoment:
    """Moment de repas selon l'heure locale de l'utilisateur."""
    for start, end, moment in _SCHEDULE:
        if start <= now.hour < end:
            return moment
    return _LATE


def priority_items(items: Iterable[InventoryItem], limit: int = 5) -> list[InventoryItem]:
    """Aliments expirés ou qui expirent bientôt, dans l'ordre du backend."""
    urgent = [i for i in items if i.expiry_status in {"expired", "expiring_soon"}]
    return urgent[:limit]


def unique_names(
    items: Iterable[InventoryItem],
    *,
    statuses: tuple[str, ...] = ("expiring_soon",),
    limit: int = 3,
) -> list[str]:
    """Noms des aliments à utiliser d'abord, sans doublon (plusieurs lots du même produit).

    Seuls les aliments qui périment bientôt comptent : un aliment périmé ne se cuisine pas,
    et le générateur de recettes le refuse (règle 2 du prompt, validateur).
    """
    seen: set[str] = set()
    names: list[str] = []
    for item in items:
        key = item.name.strip().casefold()
        if item.expiry_status not in statuses or key in seen:
            continue
        seen.add(key)
        names.append(item.name.strip())
        if len(names) == limit:
            break
    return names


def greeting_name(display_name: str | None, email: str | None) -> str:
    """Prénom du profil, sinon la partie avant @ du courriel, sinon rien."""
    if display_name and display_name.strip():
        return display_name.strip()
    if email and "@" in email:
        return email.split("@", 1)[0]
    return ""
