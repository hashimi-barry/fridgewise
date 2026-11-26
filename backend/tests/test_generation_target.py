"""Étape 5 : mode plat ciblé — classement vérifié contre le stock, liste d'épicerie (shopping_needs)."""

import json
import uuid
from decimal import Decimal

import pytest

from app.schemas.generation import LLMRecipe
from app.services.generation.loop import generate_recipe
from app.services.generation.target import target_outcome
from app.services.generation.validator import GenerationContext, validate_recipe
from app.services.llm.fake import FakeLLMClient

PATES, TOMATES, LAIT1, LAIT2, VIEUX = (uuid.uuid4() for _ in range(5))
INVENTORY = [
    {"id": PATES, "name": "Pâtes penne", "quantity": 500, "unit": "g", "expiry_status": "ok"},
    {"id": TOMATES, "name": "Tomates", "quantity": 3, "unit": "unit", "expiry_status": "expiring_soon"},
    {"id": LAIT1, "name": "Lait 2 %", "quantity": 300, "unit": "ml", "expiry_status": "expiring_soon"},
    {"id": LAIT2, "name": "Lait 2 %", "quantity": 400, "unit": "ml", "expiry_status": "ok"},
    {"id": VIEUX, "name": "Parmesan", "quantity": 100, "unit": "g", "expiry_status": "expired"},
]
PROFILE = {"excluded_ingredients": [], "dietary_preferences": [], "max_prep_minutes": None, "household_size": 2}


def ctx(**kw):
    return GenerationContext.build(INVENTORY, PROFILE, **{"mode": "target", "dish": "Pâtes sauce rosée", **kw})


def ing(nom, quantite, unite, item=None, statut="disponible", substitut=None):
    return {"item_id": str(item) if item else None, "nom": nom, "quantite": quantite, "unite": unite,
            "statut": statut, "substitut": substitut}


def recipe(*ingredients):
    return {"titre": "Pâtes sauce rosée", "type_repas": "souper", "temps_min": 25,
            "ingredients": list(ingredients), "etapes": ["Cuire les pâtes", "Préparer la sauce"],
            "justification": "Les tomates périment bientôt"}


def validate(*ingredients, context=None):
    data = recipe(*ingredients)
    return validate_recipe(LLMRecipe.model_validate(data), context or ctx(), data)


def codes(result):
    return [(e["field"], e["code"]) for e in result.errors]


# --- Classement vérifié contre le stock réel ------------------------------------------

def test_missing_but_actually_in_stock_is_rejected():
    result = validate(ing("Pâtes", 200, "g", statut="manquant_obligatoire"))   # lot « Pâtes penne »
    assert codes(result) == [("ingredients.0.statut", "available_in_stock")]
    assert str(PATES) in result.errors[0]["message"]                         # item_id fourni au LLM


@pytest.mark.parametrize("ingredient", [
    ing("Lait", 700, "ml", statut="manquant_facultatif"),                    # 300 + 400 : deux lots suffisent
    ing("Tomates", 2, "unit", statut="manquant_obligatoire"),
])
def test_missing_in_stock_detected(ingredient):
    assert [c for _, c in codes(validate(ingredient))] == ["available_in_stock"]


@pytest.mark.parametrize("ingredient", [
    ing("Lait", 800, "ml", statut="manquant_obligatoire"),                   # stock insuffisant (700)
    ing("Parmesan", 30, "g", statut="manquant_obligatoire"),                 # lot périmé
    ing("Tomates", 200, "g", statut="manquant_obligatoire"),                 # autre unité
    ing("Lait de coco", 200, "ml", statut="manquant_obligatoire"),           # pas le même aliment
    ing("Crème 35 %", 200, "ml", statut="manquant_obligatoire"),             # absent du stock
])
def test_legitimately_missing(ingredient):
    assert validate(ingredient).errors == []


def test_classification_check_applies_to_suggested_meals_too():
    result = validate(ing("Tomates", 1, "unit", statut="manquant_facultatif"), context=ctx(mode="generate", dish=None))
    assert [c for _, c in codes(result)] == ["available_in_stock"]


# --- Résultat du mode ciblé -------------------------------------------------------------

def test_incomplete_target_classification_and_shopping_list():
    result = validate(
        ing("Pâtes penne", 200, "g", PATES),
        ing("Tomates", 2, "unit", TOMATES),
        ing("Crème 35 %", 200, "ml", statut="manquant_obligatoire"),
        ing("Basilic", 5, "g", statut="manquant_facultatif", substitut="Persil séché"),
    )
    assert result.accepted
    outcome = target_outcome(result, ctx())
    assert not outcome.complete and outcome.recipe_create is None            # rien à enregistrer

    c = outcome.classification
    assert [i["name"] for i in c["available"]] == ["Pâtes penne", "Tomates"]
    assert c["available"][0]["inventory_item_id"] == PATES
    assert c["missing_required"] == [{"name": "Crème 35 %", "quantity": Decimal("200.00"), "unit": "ml",
                                      "inventory_item_id": None, "substitute": None}]
    assert c["missing_optional"][0]["substitute"] == "Persil séché"

    # Calcul de shopping_needs (membre 2) : seulement les manquants, stock suffisant pour le reste
    assert outcome.shopping_list == [
        {"name": "Crème 35 %", "quantity": Decimal("200.00"), "unit": "ml"},
        {"name": "Basilic", "quantity": Decimal("5.00"), "unit": "g"},
    ]


def test_complete_target_returns_recipe_create():
    result = validate(ing("Pâtes penne", 200, "g", PATES), ing("Lait", 300, "ml", LAIT1),
                      ing("Basilic", 5, "g", statut="manquant_facultatif"))
    outcome = target_outcome(result, ctx())
    assert outcome.complete and outcome.recipe_create is not None
    assert [i.inventory_item_id for i in outcome.recipe_create.ingredients] == [PATES, LAIT1, None]
    assert outcome.shopping_list == [{"name": "Basilic", "quantity": Decimal("5.00"), "unit": "g"}]


def test_same_lot_used_twice_is_cumulated():
    # 300 + 300 = 600 g > 500 g en stock : refusé par check_stock (membre 2)
    result = validate(ing("Pâtes", 300, "g", PATES), ing("Pâtes (gratin)", 300, "g", PATES))
    assert [c for _, c in codes(result)] == ["insufficient_stock"]


def test_target_outcome_requires_accepted_validation():
    with pytest.raises(ValueError):
        target_outcome(validate(ing("Pâtes", 200, "g", statut="manquant_obligatoire")), ctx())


# --- Bout en bout avec la boucle et un LLM simulé -----------------------------------------

def test_target_through_regeneration():
    wrong = recipe(ing("Pâtes", 200, "g", statut="manquant_obligatoire"),
                   ing("Crème 35 %", 200, "ml", statut="manquant_obligatoire"))
    fixed = recipe(ing("Pâtes penne", 200, "g", PATES),
                   ing("Crème 35 %", 200, "ml", statut="manquant_obligatoire"))
    llm = FakeLLMClient([json.dumps(wrong, ensure_ascii=False), json.dumps(fixed, ensure_ascii=False)])
    result = generate_recipe(llm, ctx())
    assert result.ok and result.attempts[0].errors[0]["code"] == "available_in_stock"
    assert str(PATES) in llm.calls[1][-1]["content"]                          # item_id renvoyé au LLM

    outcome = target_outcome(result.validation, ctx())
    assert not outcome.complete
    assert outcome.shopping_list == [{"name": "Crème 35 %", "quantity": Decimal("200.00"), "unit": "ml"}]
