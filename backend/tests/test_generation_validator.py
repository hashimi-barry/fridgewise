"""Étape 3 : validateur déterministe — règles (a) à (e) et conversion en RecipeCreate."""

import uuid
from decimal import Decimal

import pytest

from app.schemas.generation import LLMRecipe, MealType
from app.schemas.recipes import RecipeCreate
from app.services.generation.validator import GenerationContext, validate_recipe

OEUFS, LAIT, BEURRE_ARACHIDE, POULET = (uuid.uuid4() for _ in range(4))
INVENTORY = [  # lignes au format de GET /inventory (ids en chaîne comme le faux dépôt, ou UUID)
    {"id": str(OEUFS), "name": "Oeufs", "quantity": 6, "unit": "unit"},
    {"id": LAIT, "name": "Lait 2 %", "quantity": Decimal("1000.00"), "unit": "ml"},
    {"id": str(BEURRE_ARACHIDE), "name": "Beurre d'arachide", "quantity": 500.0, "unit": "g"},
    {"id": str(POULET), "name": "Poulet", "quantity": 400, "unit": "g"},
]
PROFILE = {"excluded_ingredients": [], "dietary_preferences": [], "max_prep_minutes": 30, "household_size": 2}


def ing(nom, quantite, unite, item=None, statut="disponible", substitut=None):
    return {"item_id": str(item) if item else None, "nom": nom, "quantite": quantite, "unite": unite,
            "statut": statut, "substitut": substitut}


def recipe(*ingredients, **overrides):
    data = {"titre": "Omelette", "type_repas": "souper", "temps_min": 15,
            "ingredients": list(ingredients) or [ing("Oeufs", 3, "unit", OEUFS)],
            "etapes": ["Battre les oeufs", "Cuire"], "justification": "Oeufs à consommer bientôt", **overrides}
    return LLMRecipe.model_validate(data), data


def ctx(profile=None, *, mode="generate", meal_type=MealType.souper, available_minutes=None):
    return GenerationContext.build(INVENTORY, {**PROFILE, **(profile or {})}, mode=mode,
                                   meal_type=meal_type, available_minutes=available_minutes)


def validate(*ingredients, context=None, **overrides):
    r, data = recipe(*ingredients, **overrides)
    return validate_recipe(r, context or ctx(), data)


def codes(result):
    return [(e["field"], e["code"]) for e in result.errors]


# --- Recette valide -> corps exact de POST /recipes --------------------------------

def test_valid_recipe_becomes_recipe_create():
    result = validate(
        ing("Oeufs", 3, "unit", OEUFS),
        ing("Lait", 0.1, "l", LAIT),                                          # 0,1 l -> 100 ml
        ing("Ciboulette", 5, "g", statut="manquant_facultatif", substitut="Persil"),
    )
    assert result.accepted and codes(result) == []
    body = result.recipe_create
    assert isinstance(body, RecipeCreate)
    assert (body.title, body.servings, body.prep_minutes) == ("Omelette", 2, 15)
    assert body.instructions == ["Battre les oeufs", "Cuire"]
    assert [(i.name, i.quantity, i.unit.value, i.inventory_item_id) for i in body.ingredients] == [
        ("Oeufs", Decimal("3.00"), "unit", OEUFS),
        ("Lait", Decimal("100.00"), "ml", LAIT),
        ("Ciboulette", Decimal("5.00"), "g", None),                           # manquant -> null
    ]
    # sortie du LLM conservée telle quelle (statut, substitut, justification…)
    assert body.llm_payload["ingredients"][2]["substitut"] == "Persil"
    assert body.llm_payload["justification"] == "Oeufs à consommer bientôt"
    # RecipeCreate sérialisé = corps JSON accepté par POST /recipes
    RecipeCreate.model_validate(body.model_dump(mode="json"))


# --- (a) item_id existant ---------------------------------------------------------

def test_a_hallucinated_or_missing_item_id():
    result = validate(
        ing("Oeufs", 3, "unit", uuid.uuid4()),                                # UUID inconnu
        {**ing("Lait", 100, "ml"), "item_id": "lait-01"},                    # pas un UUID
        ing("Beurre", 10, "g"),                                              # disponible sans item_id
    )
    assert codes(result) == [
        ("ingredients.1.item_id", "item_not_found"),
        ("ingredients.2.item_id", "missing_item_id"),
        ("ingredients.0.item_id", "item_not_found"),                         # via check_stock (membre 2)
    ]
    assert result.recipe_create is None


def test_missing_ingredient_must_not_have_item_id():
    result = validate(ing("Oeufs", 3, "unit", OEUFS), ing("Lait", 100, "ml", LAIT, statut="manquant_facultatif"))
    # … et il est en stock : le classement est faux aussi
    assert codes(result) == [("ingredients.1.item_id", "unexpected_item_id"),
                             ("ingredients.1.statut", "available_in_stock")]


# --- (b) quantité <= stock, après conversion ----------------------------------------

def test_b_insufficient_stock_after_conversion_and_cumulated():
    result = validate(
        ing("Lait", 1.5, "l", LAIT),                                          # 1500 ml > 1000 ml
        ing("Oeufs", 4, "unit", OEUFS),
        ing("Oeufs (dorure)", 3, "unit", OEUFS),                              # 4 + 3 > 6
    )
    assert sorted(codes(result)) == [("ingredients.0.quantite", "insufficient_stock"),
                                     ("ingredients.1.quantite", "insufficient_stock")]


def test_b_exact_stock_is_ok():
    assert validate(ing("Lait", 1, "l", LAIT)).accepted


# --- (c) unités ---------------------------------------------------------------------

@pytest.mark.parametrize(("quantite", "unite", "expected"), [
    (1, "pincée", ("ingredients.0.unite", "unknown_unit")),
    (1, "tasse", ("ingredients.0.unite", "unknown_unit")),
    ("beaucoup", "unit", ("ingredients.0.quantite", "invalid_quantity")),
    (0, "unit", ("ingredients.0.quantite", "invalid_quantity")),
    (-2, "unit", ("ingredients.0.quantite", "invalid_quantity")),
    (3, "g", ("ingredients.0.unite", "unit_mismatch")),                      # lot en « unit »
])
def test_c_units(quantite, unite, expected):
    assert codes(validate(ing("Oeufs", quantite, unite, OEUFS))) == [expected]


def test_c_aliases_converted_to_canonical():
    result = validate(ing("Oeufs", "3", "pièces", OEUFS), ing("Poulet", "0,2", "kg", POULET))
    assert result.accepted
    assert [(i.quantity, i.unit.value) for i in result.recipe_create.ingredients] == [
        (Decimal("3.00"), "unit"), (Decimal("200.00"), "g")]


# --- (d) aucun manquant obligatoire en repas suggéré ---------------------------------

@pytest.mark.parametrize("mode", ["generate", "suggestion"])
def test_d_missing_required_refused_outside_target(mode):
    result = validate(ing("Oeufs", 3, "unit", OEUFS), ing("Fromage", 50, "g", statut="manquant_obligatoire"),
                      context=ctx(mode=mode))
    assert codes(result) == [("ingredients.1.statut", "missing_required_not_allowed")]


def test_d_missing_required_allowed_in_target_but_not_saved():
    result = validate(ing("Oeufs", 3, "unit", OEUFS), ing("Fromage", 50, "g", statut="manquant_obligatoire"),
                      context=ctx(mode="target", meal_type=None))
    assert result.accepted and result.recipe_create is None                 # recette incomplète
    assert [i.name for i in result.missing_required] == ["Fromage"]


def test_d_target_complete_is_saved():
    result = validate(ing("Oeufs", 3, "unit", OEUFS), context=ctx(mode="target", meal_type=None))
    assert result.recipe_create is not None


# --- (e) exclusions, préférences, temps ----------------------------------------------

def test_e_excluded_on_name_lot_and_substitute():
    result = validate(
        ing("Huile d'arachide", 10, "ml", statut="manquant_facultatif"),
        ing("Beurre", 20, "g", BEURRE_ARACHIDE),                               # nom anodin, lot exclu
        ing("Ciboulette", 5, "g", statut="manquant_facultatif", substitut="Cacahuètes et arachides"),
        context=ctx({"excluded_ingredients": ["arachides"]}),
    )
    assert codes(result) == [("ingredients.0.nom", "excluded_ingredient"),
                             ("ingredients.1.item_id", "excluded_ingredient"),
                             ("ingredients.2.substitut", "excluded_ingredient")]
    assert "synonymes" in result.errors[0]["message"]


def test_e_excluded_with_ligature():
    result = validate(ing("Bœufs", 3, "unit", OEUFS), context=ctx({"excluded_ingredients": ["boeuf"]}))
    assert codes(result) == [("ingredients.0.nom", "excluded_ingredient")]


def test_e_dietary_preference():
    result = validate(ing("Poulet", 200, "g", POULET), context=ctx({"dietary_preferences": ["végétarien"]}))
    assert codes(result) == [("ingredients.0.nom", "dietary_conflict"), ("ingredients.0.item_id", "dietary_conflict")]


@pytest.mark.parametrize(("max_prep", "available", "temps", "ok"), [
    (30, None, 30, True),
    (30, None, 31, False),
    (30, 20, 25, False),        # le plus petit des deux limites
    (None, None, 600, True),    # aucune limite
    (None, 45, 40, True),
])
def test_e_time_limit(max_prep, available, temps, ok):
    result = validate(temps_min=temps, context=ctx({"max_prep_minutes": max_prep}, available_minutes=available))
    assert result.accepted is ok
    if not ok:
        assert codes(result) == [("temps_min", "too_long")]


# --- Type de repas et accumulation des erreurs ---------------------------------------

def test_wrong_meal_type():
    assert codes(validate(type_repas="collation")) == [("type_repas", "wrong_meal_type")]


def test_all_errors_reported_together():
    result = validate(ing("Oeufs", 10, "unit", OEUFS), ing("Sel", 1, "pincée"),
                      type_repas="diner", temps_min=90)
    assert {c for _, c in codes(result)} == {"wrong_meal_type", "too_long", "insufficient_stock",
                                            "unknown_unit", "missing_item_id"}


def test_payload_too_large_reported_as_error():
    r, data = recipe()
    result = validate_recipe(r, ctx(), {**data, "notes": "x" * 70_000})
    assert result.recipe_create is None and [e["code"] for e in result.errors] == ["invalid_recipe_format"]
