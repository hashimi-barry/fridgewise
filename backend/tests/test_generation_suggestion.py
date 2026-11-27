"""Suggestion : type de repas selon l'heure locale (aucune base, aucun appel réseau)."""

import json
import uuid
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.config import get_settings
from app.schemas.generation import MealType
from app.services.generation import suggestion
from app.services.generation.dev_responder import dev_responder
from app.services.generation.loop import generate_recipe
from app.services.generation.suggestion import (
    MEAL_HOURS,
    current_meal_type,
    meal_type_at,
    meal_type_for_hour,
)
from app.services.generation.validator import GenerationContext
from app.services.llm.fake import FakeLLMClient

TORONTO = ZoneInfo("America/Toronto")


@pytest.mark.parametrize(("hour", "minute", "meal"), [
    (0, 0, MealType.collation),
    (4, 59, MealType.collation),
    (5, 0, MealType.dejeuner),
    (10, 59, MealType.dejeuner),
    (11, 0, MealType.diner),
    (14, 59, MealType.diner),
    (15, 0, MealType.collation),
    (16, 59, MealType.collation),
    (17, 0, MealType.souper),
    (20, 59, MealType.souper),
    (21, 0, MealType.collation),
    (23, 59, MealType.collation),
])
def test_boundaries(hour, minute, meal):
    assert meal_type_for_hour(hour) is meal
    assert meal_type_at(datetime(2026, 11, 27, hour, minute, tzinfo=TORONTO), TORONTO) is meal


@pytest.mark.parametrize("hour", [-1, 24, 99])
def test_invalid_hour(hour):
    with pytest.raises(ValueError):
        meal_type_for_hour(hour)


def test_every_hour_has_a_meal():
    meals = [meal_type_for_hour(h) for h in range(24)]
    assert meals.count(MealType.dejeuner) == 6
    assert meals.count(MealType.diner) == 4
    assert meals.count(MealType.souper) == 4
    assert meals.count(MealType.collation) == 10


def test_ranges_do_not_overlap():
    hours = [h for first, last in MEAL_HOURS.values() for h in range(first, last + 1)]
    assert len(hours) == len(set(hours))


def test_ranges_are_read_from_the_constant(monkeypatch):
    monkeypatch.setitem(MEAL_HOURS, MealType.souper, (16, 20))
    assert meal_type_for_hour(16) is MealType.souper


def test_converted_to_local_time():
    # 12 h UTC = 7 h à Toronto (heure normale, novembre) : déjeuner, pas dîner
    assert meal_type_at(datetime(2026, 11, 27, 12, 0, tzinfo=UTC), "America/Toronto") is MealType.dejeuner
    # 0 h 30 UTC = 19 h 30 la veille à Toronto : souper
    assert meal_type_at(datetime(2026, 11, 27, 0, 30, tzinfo=UTC), TORONTO) is MealType.souper
    # Heure d'été (juillet, UTC-4) : 15 h UTC = 11 h à Toronto
    assert meal_type_at(datetime(2026, 7, 1, 15, 0, tzinfo=UTC), TORONTO) is MealType.diner


def test_fixed_offset_timezone():
    moment = datetime(2026, 11, 27, 8, 0, tzinfo=timezone(timedelta(hours=-5)))
    assert meal_type_at(moment, TORONTO) is MealType.dejeuner


def test_naive_datetime_is_refused():
    with pytest.raises(ValueError, match="fuseau"):
        meal_type_at(datetime(2026, 11, 27, 8, 0), TORONTO)


def test_current_meal_type_uses_app_timezone(monkeypatch):
    monkeypatch.setattr(get_settings(), "app_timezone", "Asia/Tokyo")
    # 23 h UTC = 8 h le lendemain à Tokyo
    assert current_meal_type(datetime(2026, 11, 27, 23, 0, tzinfo=UTC)) is MealType.dejeuner


def test_local_now_is_aware_and_in_app_timezone():
    now = suggestion.local_now()
    assert now.tzinfo is not None
    assert str(now.tzinfo) == get_settings().app_timezone


# --- Avec la boucle de génération ------------------------------------------------

OEUFS = uuid.uuid4()
INVENTORY = [{"id": OEUFS, "name": "Oeufs", "quantity": 6, "unit": "unit", "days_until_expiry": 4,
              "expiry_status": "ok"}]


def _ctx(meal: MealType) -> GenerationContext:
    return GenerationContext.build(INVENTORY, {}, mode="suggestion", meal_type=meal)


def _recipe(meal: str) -> str:
    return json.dumps({"titre": "Oeufs brouillés", "type_repas": meal, "temps_min": 10,
                       "ingredients": [{"item_id": str(OEUFS), "nom": "Oeufs", "quantite": 2, "unite": "unit",
                                        "statut": "disponible"}],
                       "etapes": ["Battre", "Cuire"], "justification": "Rapide"}, ensure_ascii=False)


def test_wrong_meal_type_is_regenerated():
    meal = meal_type_at(datetime(2026, 11, 27, 8, 0, tzinfo=TORONTO), TORONTO)
    llm = FakeLLMClient([_recipe("souper"), _recipe("dejeuner")])
    result = generate_recipe(llm, _ctx(meal))
    assert result.ok
    assert [a.accepted for a in result.attempts] == [False, True]
    assert result.attempts[0].errors[0]["code"] == "wrong_meal_type"
    assert '"mode": "suggestion"' in llm.calls[0][-1]["content"]
    assert '"type_repas": "dejeuner"' in llm.calls[0][-1]["content"]


def test_missing_required_refused_in_suggestion_mode():
    missing = json.loads(_recipe("collation"))
    missing["ingredients"].append({"item_id": None, "nom": "Farine", "quantite": 100, "unite": "g",
                                   "statut": "manquant_obligatoire"})
    llm = FakeLLMClient([json.dumps(missing, ensure_ascii=False)] * 3)
    result = generate_recipe(llm, _ctx(MealType.collation))
    assert not result.ok


@pytest.mark.parametrize("meal", list(MealType))
def test_dev_responder_follows_the_chosen_meal(meal):
    result = generate_recipe(FakeLLMClient(responder=dev_responder), _ctx(meal))
    assert result.ok and result.recipe_create is not None
