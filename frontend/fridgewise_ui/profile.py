"""Logique de l'écran Profil, indépendante de Streamlit (testable)."""

from __future__ import annotations

from collections.abc import Iterable

from fridgewise_ui.contracts import Profile, ProfileUpdate

# Suggestions proposées dans les listes ; l'utilisateur peut en saisir d'autres.
DIET_SUGGESTIONS: tuple[str, ...] = (
    "végétarien",
    "végétalien",
    "pescétarien",
    "sans gluten",
    "sans lactose",
    "halal",
    "casher",
    "faible en sodium",
)
EXCLUDED_SUGGESTIONS: tuple[str, ...] = (
    "arachides",
    "noix",
    "fruits de mer",
    "poisson",
    "porc",
    "champignons",
    "coriandre",
    "piment",
)
MAX_DIETS = 20
MAX_EXCLUDED = 50
TAG_MAX = 40
PREP_MIN, PREP_MAX = 5, 600
HOUSEHOLD_MIN, HOUSEHOLD_MAX = 1, 20


def normalize_tags(tags: Iterable[str]) -> list[str]:
    """Nettoie une liste saisie : espaces retirés, vides et doublons supprimés
    (sans tenir compte des majuscules), ordre conservé."""
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        clean = " ".join(str(tag).split())
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            result.append(clean)
    return result


def build_profile_update(
    profile: Profile,
    *,
    display_name: str,
    dietary_preferences: Iterable[str],
    excluded_ingredients: Iterable[str],
    max_prep_minutes: int | None,
    household_size: int,
) -> ProfileUpdate | None:
    """PATCH avec seulement les champs modifiés ; ``None`` si rien n'a changé.

    Lève ``ValueError`` (via Pydantic) si une valeur sort des limites du backend.
    """
    changes: dict = {}
    name = display_name.strip() or None
    if name != profile.display_name:
        changes["display_name"] = name
    diets = normalize_tags(dietary_preferences)
    if diets != profile.dietary_preferences:
        changes["dietary_preferences"] = diets
    excluded = normalize_tags(excluded_ingredients)
    if excluded != profile.excluded_ingredients:
        changes["excluded_ingredients"] = excluded
    if max_prep_minutes != profile.max_prep_minutes:
        changes["max_prep_minutes"] = max_prep_minutes
    if household_size != profile.household_size:
        changes["household_size"] = household_size
    return ProfileUpdate(**changes) if changes else None
