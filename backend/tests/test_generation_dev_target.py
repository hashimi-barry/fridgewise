"""B5 : LLM de développement en mode /target — recette crédible pour le plat demandé.

Inventaire = celui du compte démo (database/seed.sql), foyer de 2. Chaque résultat passe
par la vraie boucle et le vrai validateur : il doit être accepté dès la 1re tentative.
"""

import json
import uuid

import pytest

from app.services.generation.dev_dishes import DISHES
from app.services.generation.dev_responder import dev_responder
from app.services.generation.loop import generate_recipe
from app.services.generation.target import target_outcome
from app.services.generation.validator import GenerationContext
from app.services.llm.fake import FakeLLMClient

DEMO = [  # (nom, quantité, unité, statut de péremption)
    ("Lait 2 %", 1000, "ml", "expiring_soon"),
    ("Oeufs", 6, "unit", "ok"),
    ("Épinards", 200, "g", "expiring_soon"),
    ("Poivron rouge", 2, "unit", "ok"),
    ("Poitrine de poulet", 450, "g", "ok"),
    ("Fromage cheddar", 250, "g", "ok"),
    ("Riz basmati", 900, "g", "unknown"),
    ("Pâtes penne", 500, "g", "unknown"),
    ("Tomates en conserve", 796, "ml", "ok"),
    ("Yogourt nature", 750, "g", "expired"),
]
INVENTORY = [{"id": uuid.uuid4(), "name": n, "quantity": q, "unit": u, "expiry_status": s} for n, q, u, s in DEMO]
PROFILE = {"excluded_ingredients": [], "dietary_preferences": [], "max_prep_minutes": 30, "household_size": 2}


def run(dish, profile=None):
    ctx = GenerationContext.build(INVENTORY, profile or PROFILE, mode="target", dish=dish)
    llm = FakeLLMClient(responder=dev_responder)
    result = generate_recipe(llm, ctx)
    assert result.ok, result.last_errors
    return result, target_outcome(result.validation, ctx), json.loads(result.attempts[-1].raw_output)


def names(outcome, group):
    return [line["name"] for line in outcome.classification[group]]


def test_omelette_is_complete_with_demo_stock():
    result, outcome, raw = run("Omelette")
    assert len(result.attempts) == 1
    assert raw["titre"] == "Omelette"
    assert outcome.complete is True and outcome.recipe_create is not None
    assert "Oeufs" in names(outcome, "available") and "Fromage cheddar" in names(outcome, "available")
    oeufs = next(i for i in raw["ingredients"] if i["nom"] == "Oeufs")
    assert oeufs["quantite"] == 6  # 3 par portion × 2


def test_pasta_with_cream_misses_the_cream():
    result, outcome, raw = run("Pâtes à la crème")
    assert len(result.attempts) == 1
    assert outcome.complete is False and outcome.recipe_create is None
    assert "Pâtes penne" in names(outcome, "available")
    assert names(outcome, "missing_required") == ["Crème 35 %"]
    assert "Champignons" in names(outcome, "missing_optional")
    # shopping_needs (membre 2) : obligatoires seulement, les champignons facultatifs n'y sont pas
    assert [row["name"] for row in outcome.shopping_list] == ["Crème 35 %"]
    assert "Crème 35 %" in raw["justification"]


def test_chicken_curry_uses_chicken_and_rice_and_misses_coconut_milk():
    _, outcome, _ = run("Poulet au curry")
    assert {"Poitrine de poulet", "Riz basmati"} <= set(names(outcome, "available"))
    assert {"Lait de coco", "Pâte de curry"} <= set(names(outcome, "missing_required"))
    assert outcome.complete is False


def test_expired_lot_is_not_used():
    # « Yogourt nature » est périmé : un plat qui en demande l'a en manquant, pas en stock
    _, outcome, _ = run("Yogourt")
    assert "Yogourt nature" not in names(outcome, "available")
    assert "Yogourt" in names(outcome, "missing_required")


def test_unknown_dish_uses_stock_words_and_main_word():
    _, outcome, raw = run("Tajine de poulet")
    assert raw["titre"] == "Tajine de poulet"
    assert "Poitrine de poulet" in names(outcome, "available")
    assert names(outcome, "missing_required") == ["Tajine"]
    assert outcome.complete is False


def test_excluded_ingredient_is_dropped_on_regeneration():
    profile = {**PROFILE, "excluded_ingredients": ["champignon"]}
    result, outcome, _ = run("Pâtes à la crème", profile)
    assert len(result.attempts) == 2 and result.attempts[0].errors[0]["code"] == "excluded_ingredient"
    assert "Champignons" not in names(outcome, "missing_optional")


def test_time_capped_by_profile():
    _, _, raw = run("Quiche")  # 45 minutes, profil : 30 au plus
    assert raw["temps_min"] == 30


@pytest.mark.parametrize("dish", [" ".join(d.mots_cles) for d in DISHES])
def test_every_known_dish_is_accepted_first_time(dish):
    result, outcome, _ = run(dish)
    assert len(result.attempts) == 1
    assert outcome.classification["available"] or outcome.classification["missing_required"]


def test_generate_mode_is_unchanged():
    ctx = GenerationContext.build(INVENTORY, PROFILE, mode="generate")
    result = generate_recipe(FakeLLMClient(responder=dev_responder), ctx)
    raw = json.loads(result.attempts[-1].raw_output)
    assert result.ok and raw["titre"].startswith("Poêlée ")
    assert all(i["statut"] == "disponible" for i in raw["ingredients"])
