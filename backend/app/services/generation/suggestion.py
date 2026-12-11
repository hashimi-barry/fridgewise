"""Suggestion selon l'heure (membre 4) : quel repas proposer maintenant ?

POST /recipes/suggestion génère comme /generate, mais le type de repas n'est pas demandé :
il est déduit de l'heure locale (fuseau `app_timezone`, America/Toronto par défaut).

Les plages horaires sont une PROPOSITION en attente de validation par l'équipe : elles sont
toutes dans `MEAL_HOURS` ci-dessous, seul endroit à modifier.
"""

from __future__ import annotations

from datetime import datetime, tzinfo
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.schemas.generation import MealType

# Plages horaires (heures de début incluses, heures de fin incluses : 10 = jusqu'à 10 h 59).
# Hors de ces plages (15 h à 16 h 59, 21 h à 4 h 59) : collation.
# Proposition à valider par l'équipe, voir docs/generation.md.
MEAL_HOURS: dict[MealType, tuple[int, int]] = {
    MealType.dejeuner: (5, 10),
    MealType.diner: (11, 14),
    MealType.souper: (17, 20),
}
DEFAULT_MEAL = MealType.collation


def meal_type_for_hour(hour: int) -> MealType:
    """Heure locale (0 à 23) -> type de repas."""
    if not 0 <= hour <= 23:
        raise ValueError(f"Heure invalide : {hour} (attendu : 0 à 23)")
    for meal, (first, last) in MEAL_HOURS.items():
        if first <= hour <= last:
            return meal
    return DEFAULT_MEAL


def meal_type_at(moment: datetime, tz: tzinfo | str) -> MealType:
    """Type de repas à l'instant `moment`, vu dans le fuseau `tz`.

    `moment` doit porter un fuseau : une heure « naïve » dépendrait silencieusement
    de l'horloge du serveur.
    """
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("L'instant doit porter un fuseau horaire")
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    return meal_type_for_hour(moment.astimezone(zone).hour)


def local_now() -> datetime:
    """Maintenant, dans le fuseau de l'application (dépendance FastAPI remplaçable en test)."""
    return datetime.now(ZoneInfo(get_settings().app_timezone))


def current_meal_type(now: datetime | None = None) -> MealType:
    """Type de repas à proposer maintenant (ou à l'instant `now`, pour les tests)."""
    tz = get_settings().app_timezone
    return meal_type_at(now if now is not None else datetime.now(ZoneInfo(tz)), tz)
