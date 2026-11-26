"""Étape 3 : sortie brute du LLM -> LLMRecipe ou erreurs (jamais d'exception)."""

import json

import pytest

from app.schemas.generation import IngredientStatus, MealType
from app.services.generation.parsing import MAX_RAW_CHARS, parse_llm_output

VALID = {
    "titre": "Omelette", "type_repas": "souper", "temps_min": 15,
    "ingredients": [
        {"item_id": "11111111-1111-1111-1111-111111111111", "nom": "Oeufs", "quantite": 3,
         "unite": "unit", "statut": "disponible"},
        {"item_id": None, "nom": "Ciboulette", "quantite": "5", "unite": "g",
         "statut": "manquant_facultatif", "substitut": "persil"},
    ],
    "etapes": ["Battre", "Cuire"],
    "justification": "Les oeufs expirent dans 2 jours",
}


def test_valid_json():
    result = parse_llm_output(json.dumps(VALID))
    assert result.errors == [] and result.payload == VALID
    assert result.recipe.type_repas is MealType.souper
    assert result.recipe.ingredients[1].statut is IngredientStatus.manquant_facultatif


def test_markdown_fence_is_stripped():
    result = parse_llm_output(f"```json\n{json.dumps(VALID)}\n```")
    assert result.errors == [] and result.recipe.titre == "Omelette"


def test_extra_fields_ignored():
    result = parse_llm_output(json.dumps({**VALID, "calories": 400}))
    assert result.errors == []


@pytest.mark.parametrize(("raw", "code"), [
    (None, "empty_output"),
    ("   ", "empty_output"),
    ("Voici votre recette : {", "invalid_json"),
    ("[1, 2]", "invalid_json"),
    ("x" * (MAX_RAW_CHARS + 1), "output_too_long"),
])
def test_unusable_output(raw, code):
    result = parse_llm_output(raw)
    assert result.recipe is None and [e["code"] for e in result.errors] == [code]


@pytest.mark.parametrize(("change", "field"), [
    ({"type_repas": "brunch"}, "type_repas"),
    ({"temps_min": 0}, "temps_min"),
    ({"etapes": []}, "etapes"),
    ({"titre": "  "}, "titre"),
    ({"ingredients": [{**VALID["ingredients"][0], "statut": "peut-etre"}]}, "ingredients.0.statut"),
])
def test_format_errors_point_to_field(change, field):
    result = parse_llm_output(json.dumps({**VALID, **change}))
    assert result.recipe is None and result.payload is not None
    assert field in [e["field"] for e in result.errors]
    assert all(e["code"] == "invalid_format" for e in result.errors)


def test_missing_field():
    data = dict(VALID)
    del data["justification"]
    result = parse_llm_output(json.dumps(data))
    assert [e["field"] for e in result.errors] == ["justification"]
