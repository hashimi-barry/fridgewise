"""Garde-fou anti-divergence : nos modèles contre l'OpenAPI réel du backend.

L'instantané ``tests/contract/openapi.json`` est généré depuis le FastAPI du
membre 2 par ``scripts/update_openapi_snapshot.py``. Si un champ est renommé,
ajouté ou retiré côté backend, ces tests échouent et pointent l'écart.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fridgewise_ui import contracts as c
from fridgewise_ui.contracts.auth import SignUpResponse
from fridgewise_ui.contracts.common import CATEGORIES, UNITS
from fridgewise_ui.contracts.generation import MEAL_TYPES, AttemptOut
from fridgewise_ui.contracts.inventory import ConsumedLine

SNAPSHOT = json.loads(
    (Path(__file__).parent / "contract" / "openapi.json").read_text(encoding="utf-8")
)
SCHEMAS = SNAPSHOT["components"]["schemas"]

# Modèle du frontend → schéma du backend
RESPONSES = {
    c.AuthSession: "AuthSession",
    c.AuthUser: "AuthUser",
    SignUpResponse: "SignUpResponse",
    c.CategoryOption: "CategoryOut",
    c.InventoryItem: "InventoryItem",
    ConsumedLine: "ConsumedLine",
    c.ConsumeResult: "ConsumeResult",
    c.Profile: "Profile",
    c.Recipe: "Recipe",
    c.RecipeIngredient: "RecipeIngredient",
    c.RecipeSummary: "RecipeSummary",
    c.ShoppingItem: "ShoppingItem",
    c.FromRecipeResult: "FromRecipeResult",
    c.ExtractedItem: "ExtractedItem",
    c.ExtractionResult: "ExtractionResult",
    AttemptOut: "AttemptOut",
    c.GenerationInfo: "GenerationInfo",
    c.GenerateResponse: "GenerateResponse",
    c.TargetLine: "TargetLine",
    c.Classification: "Classification",
    c.ShoppingNeed: "ShoppingNeed",
    c.TargetResponse: "TargetResponse",
}
REQUESTS = {
    c.SignUpRequest: "SignUpRequest",
    c.LoginRequest: "LoginRequest",
    c.InventoryItemCreate: "InventoryItemCreate",
    c.InventoryItemUpdate: "InventoryItemUpdate",
    c.ProfileUpdate: "ProfileUpdate",
    c.ShoppingItemCreate: "ShoppingItemCreate",
    c.ShoppingItemUpdate: "ShoppingItemUpdate",
    c.PurchaseRequest: "PurchaseRequest",
    c.GenerateRequest: "GenerateRequest",
    c.TargetRequest: "TargetRequest",
    c.SuggestionRequest: "SuggestionRequest",
    c.RecipeRating: "RecipeRating",
}

# Routes appelées par HttpApi.
ENDPOINTS = [
    ("get", "/health"),
    ("post", "/api/v1/auth/signup"),
    ("post", "/api/v1/auth/login"),
    ("post", "/api/v1/auth/refresh"),
    ("post", "/api/v1/auth/logout"),
    ("get", "/api/v1/categories"),
    ("get", "/api/v1/profile"),
    ("patch", "/api/v1/profile"),
    ("get", "/api/v1/inventory"),
    ("post", "/api/v1/inventory"),
    ("post", "/api/v1/inventory/batch"),
    ("get", "/api/v1/inventory/{item_id}"),
    ("patch", "/api/v1/inventory/{item_id}"),
    ("delete", "/api/v1/inventory/{item_id}"),
    ("get", "/api/v1/recipes"),
    ("get", "/api/v1/recipes/{recipe_id}"),
    ("post", "/api/v1/recipes/{recipe_id}/consume"),
    ("post", "/api/v1/recipes/{recipe_id}/discard"),
    ("post", "/api/v1/recipes/generate"),
    ("post", "/api/v1/recipes/target"),
    ("post", "/api/v1/recipes/suggestion"),
    ("put", "/api/v1/recipes/{recipe_id}/rating"),
    ("post", "/api/v1/ai/extract"),
    ("get", "/api/v1/shopping-list"),
    ("post", "/api/v1/shopping-list"),
    ("post", "/api/v1/shopping-list/from-recipe/{recipe_id}"),
    ("patch", "/api/v1/shopping-list/{item_id}"),
    ("delete", "/api/v1/shopping-list/{item_id}"),
    ("delete", "/api/v1/shopping-list/checked"),
    ("post", "/api/v1/shopping-list/{item_id}/purchase"),
]


def _ids(mapping):
    return [model.__name__ for model in mapping]


@pytest.mark.parametrize(("model", "schema"), RESPONSES.items(), ids=_ids(RESPONSES))
def test_reponses_memes_champs_que_le_backend(model, schema):
    ours = set(model.model_fields)
    theirs = set(SCHEMAS[schema]["properties"])
    assert ours == theirs, f"{schema} : en trop {ours - theirs}, manquants {theirs - ours}"


@pytest.mark.parametrize(("model", "schema"), REQUESTS.items(), ids=_ids(REQUESTS))
def test_requetes_compatibles_avec_le_backend(model, schema):
    ours = set(model.model_fields)
    theirs = set(SCHEMAS[schema]["properties"])
    assert ours <= theirs, f"{schema} : champs refusés par le backend {ours - theirs}"
    required_theirs = set(SCHEMAS[schema].get("required", []))
    required_ours = {name for name, f in model.model_fields.items() if f.is_required()}
    assert required_theirs <= required_ours, (
        f"{schema} : obligatoires non exigés côté frontend {required_theirs - required_ours}"
    )


def test_unites_identiques():
    assert set(UNITS) == set(SCHEMAS["Unit"]["enum"])


def test_categories_identiques():
    assert set(CATEGORIES) == set(SCHEMAS["Category"]["enum"])


def test_types_de_repas_identiques():
    assert set(MEAL_TYPES) == set(SCHEMAS["MealType"]["enum"])


def test_statuts_de_recette_identiques():
    from typing import get_args

    from fridgewise_ui.contracts.common import RecipeStatus

    assert set(get_args(RecipeStatus)) == set(SCHEMAS["RecipeStatus"]["enum"])


@pytest.mark.parametrize(("method", "path"), ENDPOINTS, ids=[f"{m} {p}" for m, p in ENDPOINTS])
def test_routes_appelees_existent(method, path):
    assert method in SNAPSHOT["paths"].get(path, {}), f"{method.upper()} {path} absent du backend"


# --- Exemples du document de contrat -------------------------------------------------


def test_exemple_inventory_item_du_contrat():
    item = c.InventoryItem.model_validate(
        {
            "id": "uuid", "name": "Lait 2 %", "category": "produits_laitiers",
            "category_label": "Produits laitiers", "quantity": 2000.0, "unit": "ml",
            "expiry_date": "2026-11-23", "expiry_is_estimated": False, "source": "manual",
            "created_at": "2026-11-21T11:00:00Z", "updated_at": "2026-11-21T11:00:00Z",
            "days_until_expiry": 2, "expiry_status": "expiring_soon",
        }
    )  # fmt: skip
    assert item.expiry_status == "expiring_soon"


def test_champ_inconnu_dans_une_reponse_ignore():
    # Le backend peut ajouter un champ (ex. location) sans casser l'interface.
    user = c.AuthUser.model_validate({"id": "x", "email": "a@b.ca", "nouveau": 1})
    assert user.email == "a@b.ca"


def test_champ_inconnu_dans_une_requete_refuse():
    with pytest.raises(ValueError):
        c.InventoryItemCreate(name="Lait", quantity=1, unit="l", user_id="pirate")


def test_extraction_retire_confidence():
    extracted = c.ExtractedItem(name="Yogourt", quantity=750, unit="g", confidence=0.9)
    payload = extracted.to_create().payload()
    assert "confidence" not in payload
    assert payload["source"] == "photo"


def test_extraction_signale_les_lignes_a_verifier():
    assert c.ExtractedItem(name="Pain", confidence=0.4, quantity=1, unit="unit").needs_review
    assert c.ExtractedItem(name="Pain", confidence=0.95).needs_review  # quantité absente
    assert not c.ExtractedItem(name="Pain", confidence=0.95, quantity=1, unit="unit").needs_review


# --- Génération (section 7) ------------------------------------------------------------


def test_exemple_target_incomplet_du_contrat():
    response = c.TargetResponse.model_validate(
        {
            "complete": False, "recipe": None,
            "classification": {
                "available": [],
                "missing_required": [{"name": "Crème 35 %", "quantity": 200.0, "unit": "ml",
                                      "inventory_item_id": None, "substitute": None}],
                "missing_optional": [],
            },
            "shopping_list": [{"name": "Crème 35 %", "quantity": 200.0, "unit": "ml"}],
            "generation": {"provider": "fake", "prompt_version": "v1", "log_id": None,
                           "attempts": [{"attempt": 1, "raw_output": "{}", "accepted": True,
                                         "errors": []}]},
        }
    )  # fmt: skip
    assert not response.complete and response.recipe is None
    assert response.classification.missing_required[0].name == "Crème 35 %"


def test_demande_de_plat_vide_refusee_avant_l_envoi():
    with pytest.raises(ValueError):
        c.TargetRequest(dish="   ")


def test_demande_de_generation_ne_contient_que_les_champs_choisis():
    assert c.GenerateRequest().payload() == {}
    assert c.GenerateRequest(meal_type="souper", available_minutes=30).payload() == {
        "meal_type": "souper",
        "available_minutes": 30,
    }
    with pytest.raises(ValueError):
        c.GenerateRequest(meal_type="brunch")
