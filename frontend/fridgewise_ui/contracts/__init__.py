"""Modèles du contrat d'API, calqués sur les schémas Pydantic du backend.

Source de vérité : ``docs/api-contracts.md`` et le code du backend. La
correspondance est vérifiée par ``tests/test_contracts.py`` contre un
instantané OpenAPI (``tests/contract/openapi.json``), régénéré avec
``scripts/update_openapi_snapshot.py``.
"""

from fridgewise_ui.contracts.auth import AuthSession, AuthUser, LoginRequest, SignUpRequest
from fridgewise_ui.contracts.extraction import ExtractedItem, ExtractionResult
from fridgewise_ui.contracts.generation import (
    Classification,
    GenerateRequest,
    GenerateResponse,
    GenerationInfo,
    ShoppingNeed,
    SuggestionRequest,
    TargetLine,
    TargetRequest,
    TargetResponse,
)
from fridgewise_ui.contracts.inventory import (
    CategoryOption,
    ConsumeResult,
    InventoryItem,
    InventoryItemCreate,
    InventoryItemUpdate,
)
from fridgewise_ui.contracts.profile import Profile, ProfileUpdate
from fridgewise_ui.contracts.recipes import Recipe, RecipeIngredient, RecipeRating, RecipeSummary
from fridgewise_ui.contracts.shopping import (
    FromRecipeResult,
    PurchaseRequest,
    ShoppingItem,
    ShoppingItemCreate,
    ShoppingItemUpdate,
)

__all__ = [
    "AuthSession",
    "AuthUser",
    "CategoryOption",
    "Classification",
    "ConsumeResult",
    "ExtractedItem",
    "ExtractionResult",
    "FromRecipeResult",
    "GenerateRequest",
    "GenerateResponse",
    "GenerationInfo",
    "InventoryItem",
    "InventoryItemCreate",
    "InventoryItemUpdate",
    "LoginRequest",
    "Profile",
    "ProfileUpdate",
    "PurchaseRequest",
    "Recipe",
    "RecipeIngredient",
    "RecipeRating",
    "RecipeSummary",
    "ShoppingItem",
    "ShoppingItemCreate",
    "ShoppingItemUpdate",
    "ShoppingNeed",
    "SignUpRequest",
    "SuggestionRequest",
    "TargetLine",
    "TargetRequest",
    "TargetResponse",
]
