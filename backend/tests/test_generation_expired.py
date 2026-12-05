"""Lot périmé utilisé comme « disponible » : refusé par le validateur (code expired_item)."""

import json
import uuid

import pytest

from app.schemas.generation import LLMRecipe
from app.services.generation.loop import generate_recipe
from app.services.generation.validator import GenerationContext, validate_recipe
from app.services.llm.fake import FakeLLMClient

YOGOURT, OEUFS, LAIT, RIZ = (uuid.uuid4() for _ in range(4))
INVENTORY = [
    {"id": YOGOURT, "name": "Yogourt nature", "quantity": 750, "unit": "g", "expiry_status": "expired"},
    {"id": OEUFS, "name": "Oeufs", "quantity": 6, "unit": "unit", "expiry_status": "ok"},
    {"id": LAIT, "name": "Lait 2 %", "quantity": 1000, "unit": "ml", "expiry_status": "expiring_soon"},
    {"id": RIZ, "name": "Riz basmati", "quantity": 900, "unit": "g", "expiry_status": "unknown"},
]
PROFILE = {"excluded_ingredients": [], "dietary_preferences": [], "max_prep_minutes": 30, "household_size": 2}


def ctx(mode="generate"):
    return GenerationContext.build(INVENTORY, PROFILE, mode=mode)


def ing(nom, quantite, unite, item=None, statut="disponible"):
    return {"item_id": str(item) if item else None, "nom": nom, "quantite": quantite, "unite": unite,
            "statut": statut, "substitut": None}


def data(*ingredients):
    return {"titre": "Bol", "type_repas": "souper", "temps_min": 15, "ingredients": list(ingredients),
            "etapes": ["Préparer", "Servir"], "justification": "Test"}


def validate(*ingredients, mode="generate"):
    d = data(*ingredients)
    return validate_recipe(LLMRecipe.model_validate(d), ctx(mode), d)


def test_expired_lot_as_available_is_refused():
    result = validate(ing("Oeufs", 2, "unit", OEUFS), ing("Yogourt", 200, "g", YOGOURT))
    assert not result.accepted and result.recipe_create is None
    assert [(e["field"], e["code"]) for e in result.errors] == [("ingredients.1.item_id", "expired_item")]
    assert str(YOGOURT) in result.errors[0]["message"] and "périmé" in result.errors[0]["message"]


@pytest.mark.parametrize("mode", ["generate", "target"])
def test_expired_lot_refused_in_every_mode(mode):
    result = validate(ing("Yogourt", 200, "g", YOGOURT), mode=mode)
    assert "expired_item" in [e["code"] for e in result.errors]


@pytest.mark.parametrize(("item", "nom", "quantite", "unite"), [
    (OEUFS, "Oeufs", 2, "unit"),            # ok
    (LAIT, "Lait", 200, "ml"),              # expiring_soon : justement à utiliser
    (RIZ, "Riz", 150, "g"),                 # unknown (sans date) : permis
])
def test_lots_not_expired_are_accepted(item, nom, quantite, unite):
    assert validate(ing(nom, quantite, unite, item)).accepted


def test_expired_lot_can_stay_missing():
    # Le yogourt est périmé : le déclarer manquant (facultatif) est correct, pas « available_in_stock »
    result = validate(ing("Oeufs", 2, "unit", OEUFS), ing("Yogourt", 200, "g", statut="manquant_facultatif"))
    assert result.accepted


def test_loop_regenerates_after_expired_lot():
    bad = json.dumps(data(ing("Oeufs", 2, "unit", OEUFS), ing("Yogourt", 200, "g", YOGOURT)))
    good = json.dumps(data(ing("Oeufs", 2, "unit", OEUFS), ing("Lait", 200, "ml", LAIT)))
    llm = FakeLLMClient([bad, good])
    result = generate_recipe(llm, ctx())
    assert result.ok and len(result.attempts) == 2
    assert result.attempts[0].errors[0]["code"] == "expired_item"
    assert "expired_item" in llm.calls[1][-1]["content"]  # erreur renvoyée au LLM
