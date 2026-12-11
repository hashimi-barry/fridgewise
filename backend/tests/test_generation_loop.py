"""Étape 4 : boucle de régénération avec un LLM simulé (aucun appel réseau)."""

import json
import uuid

import pytest

from app.schemas.generation import MealType
from app.schemas.recipes import RecipeCreate
from app.services.generation.dev_responder import dev_responder
from app.services.generation.loop import MAX_RETRIES, GenerationUnavailableError, generate_recipe
from app.services.generation.validator import GenerationContext
from app.services.llm.client import LLMUnavailableError
from app.services.llm.fake import FakeLLMClient

OEUFS, EPINARDS, ARACHIDE, VIEUX = (uuid.uuid4() for _ in range(4))
INVENTORY = [
    {"id": VIEUX, "name": "Yogourt", "quantity": 500, "unit": "g", "days_until_expiry": -2, "expiry_status": "expired"},
    {"id": EPINARDS, "name": "Épinards", "quantity": 200, "unit": "g", "days_until_expiry": 1,
     "expiry_status": "expiring_soon"},
    {"id": ARACHIDE, "name": "Beurre d'arachide", "quantity": 300, "unit": "g", "days_until_expiry": 2,
     "expiry_status": "expiring_soon"},
    {"id": OEUFS, "name": "Oeufs", "quantity": 6, "unit": "unit", "days_until_expiry": 10, "expiry_status": "ok"},
]
PROFILE = {"excluded_ingredients": [], "dietary_preferences": [], "max_prep_minutes": 30, "household_size": 2}


def ctx(profile=None, **kw):
    return GenerationContext.build(INVENTORY, {**PROFILE, **(profile or {})},
                                   **{"mode": "generate", "meal_type": MealType.souper, **kw})


def output(*ingredients, **overrides):
    data = {"titre": "Omelette aux épinards", "type_repas": "souper", "temps_min": 15,
            "ingredients": list(ingredients) or [
                {"item_id": str(EPINARDS), "nom": "Épinards", "quantite": 100, "unite": "g", "statut": "disponible"},
                {"item_id": str(OEUFS), "nom": "Oeufs", "quantite": 4, "unite": "unit", "statut": "disponible"}],
            "etapes": ["Battre", "Cuire"], "justification": "Les épinards périment demain", **overrides}
    return json.dumps(data, ensure_ascii=False)


HALLUCINATED = output({"item_id": str(uuid.uuid4()), "nom": "Truffe", "quantite": 10, "unite": "g",
                       "statut": "disponible"})


def test_accepted_first_try():
    llm = FakeLLMClient([output()])
    result = generate_recipe(llm, ctx())
    assert result.ok and len(result.attempts) == 1 and result.attempts[0].accepted
    assert isinstance(result.recipe_create, RecipeCreate)
    assert result.recipe_create.llm_payload["justification"] == "Les épinards périment demain"
    assert result.provider == "fake" and result.prompt_version == "v2"


def test_rejected_then_accepted_with_errors_sent_back():
    llm = FakeLLMClient([HALLUCINATED, output()])
    result = generate_recipe(llm, ctx())
    assert result.ok and [a.accepted for a in result.attempts] == [False, True]
    assert result.attempts[0].raw_output == HALLUCINATED
    assert [e["code"] for e in result.attempts[0].errors] == ["item_not_found"]

    # 2e appel = conversation initiale + sortie rejetée + liste des erreurs
    second = llm.calls[1]
    assert [m["role"] for m in second] == ["system", "user", "assistant", "user"]
    assert second[2]["content"] == HALLUCINATED
    assert "item_not_found" in second[3]["content"] and "ingredients.0.item_id" in second[3]["content"]


def test_fails_after_two_regenerations():
    llm = FakeLLMClient(["pas du json", HALLUCINATED, output(temps_min=90), output()])
    result = generate_recipe(llm, ctx())
    assert not result.ok and result.recipe_create is None
    assert len(result.attempts) == 1 + MAX_RETRIES == 3
    assert [a.errors[0]["code"] for a in result.attempts] == ["invalid_json", "item_not_found", "too_long"]
    assert result.last_errors[0]["code"] == "too_long"
    assert llm.remaining == 1                       # pas de 4e appel
    assert len(llm.calls[2]) == 6                   # deux corrections successives dans la conversation


def test_unavailable_keeps_previous_attempts():
    llm = FakeLLMClient([HALLUCINATED, LLMUnavailableError("délai dépassé")])
    with pytest.raises(GenerationUnavailableError) as exc:
        generate_recipe(llm, ctx())
    attempts = exc.value.result.attempts_as_dicts()
    assert [(a["attempt"], a["accepted"]) for a in attempts] == [(1, False), (2, False)]
    assert attempts[1] == {"attempt": 2, "raw_output": None, "accepted": False,
                           "errors": [{"field": "recette", "code": "llm_unavailable", "message": "délai dépassé"}]}
    assert isinstance(exc.value, LLMUnavailableError)  # le routeur n'a qu'un cas à gérer (502)


def test_target_incomplete_is_ok_without_recipe_create():
    missing = {"item_id": None, "nom": "Lasagnes", "quantite": 250, "unite": "g", "statut": "manquant_obligatoire"}
    result = generate_recipe(FakeLLMClient([output(missing)]), ctx(mode="target", meal_type=None, dish="Lasagne"))
    assert result.ok and result.recipe_create is None
    assert [i.name for i in result.validation.missing_required] == ["Lasagnes"]


def test_attempts_serializable_for_logging():
    result = generate_recipe(FakeLLMClient([HALLUCINATED, output()]), ctx())
    assert json.loads(json.dumps(result.attempts_as_dicts()))[1]["accepted"] is True


# --- LLM de développement (LLM_PROVIDER=fake) ---------------------------------------

def test_dev_responder_uses_expiring_food_and_skips_expired():
    result = generate_recipe(FakeLLMClient(responder=dev_responder), ctx())
    assert result.ok
    names = [i.name for i in result.recipe_create.ingredients]
    assert names == ["Épinards", "Beurre d'arachide", "Oeufs"]   # périmé (Yogourt) sauté
    assert "Épinards" in result.recipe_create.llm_payload["justification"]


def test_dev_responder_recovers_through_regeneration():
    # Il ignore les exclusions : c'est le validateur qui le corrige à la 2e tentative
    result = generate_recipe(FakeLLMClient(responder=dev_responder), ctx({"excluded_ingredients": ["arachide"]}))
    assert result.ok and [a.accepted for a in result.attempts] == [False, True]
    assert result.attempts[0].errors[0]["code"] == "excluded_ingredient"
    assert [i.name for i in result.recipe_create.ingredients] == ["Épinards", "Oeufs"]


def test_dev_responder_respects_time_and_meal_type():
    result = generate_recipe(FakeLLMClient(responder=dev_responder),
                             ctx(meal_type=MealType.dejeuner, available_minutes=10))
    assert result.ok and result.recipe_create.prep_minutes == 10
    assert result.recipe_create.llm_payload["type_repas"] == "dejeuner"
