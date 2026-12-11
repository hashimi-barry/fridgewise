"""Logique des écrans Repas sur demande, Recette et Plat ciblé (sans Streamlit, testable)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from fridgewise_ui.contracts import (
    GenerateRequest,
    GenerationInfo,
    Recipe,
    RecipeIngredient,
    ShoppingItemCreate,
    ShoppingNeed,
    TargetLine,
    TargetRequest,
)
from fridgewise_ui.contracts.common import UNITS
from fridgewise_ui.design.tokens import format_quantity
from fridgewise_ui.shopping import build_item
from fridgewise_ui.text import GAP

MEAL_LABELS: dict[str, str] = {
    "dejeuner": "Déjeuner",
    "diner": "Dîner",
    "souper": "Souper",
    "collation": "Collation",
}

ANY_MEAL = "peu_importe"  # type de repas non envoyé au backend

# Temps disponible proposé à l'écran ; « Sans limite » laisse s'appliquer le profil.
NO_LIMIT = "Sans limite"
TIME_CHOICES: dict[str, int | None] = {
    "15 min": 15,
    "30 min": 30,
    "45 min": 45,
    "1 h": 60,
    NO_LIMIT: None,
}

# Conseil affiché sous le message du backend, selon ``error.code``.
_HINTS: dict[str, str] = {
    "generation_failed": (
        "Essayez un autre type de repas, plus de temps, ou ajoutez quelques aliments "
        "à votre inventaire."
    ),
    "llm_unavailable": "Le service d'IA ne répond pas pour le moment. Relancez quand vous voulez.",
    "timeout": (
        "La réponse a pris trop de temps. La recette a peut-être quand même été enregistrée : "
        "vérifiez « Recettes proposées » dans Repas sur demande avant de relancer."
    ),
    "network_error": (
        "La connexion a été coupée. La recette a peut-être quand même été enregistrée : "
        "vérifiez « Recettes proposées » dans Repas sur demande avant de relancer."
    ),
    "empty_inventory": "Ajoutez quelques aliments non périmés, puis relancez.",
    "invalid_recipe": "Votre inventaire a changé pendant la génération. Relancez la demande.",
}


def generation_hint(code: str) -> str | None:
    return _HINTS.get(code)


def build_generate(meal_type: str | None, minutes: int | None) -> GenerateRequest:
    """Seuls les choix faits par l'utilisateur partent au backend."""
    fields: dict[str, object] = {}
    if meal_type:
        fields["meal_type"] = meal_type
    if minutes:
        fields["available_minutes"] = minutes
    return GenerateRequest(**fields)


def build_target(dish: str, minutes: int | None) -> TargetRequest:
    """Lève ``ValidationError`` si le plat est vide ou trop long."""
    if minutes:
        return TargetRequest(dish=dish, available_minutes=minutes)
    return TargetRequest(dish=dish)


# --- Recette ------------------------------------------------------------------------

IngredientState = Literal["ok", "short", "missing", "removed"]


@dataclass(frozen=True, slots=True)
class IngredientLine:
    name: str
    amount: str
    state: IngredientState
    detail: str
    optional: bool = False
    substitute: str | None = None


def _amount(quantity: float | None, unit: str | None) -> str:
    if quantity is None or unit not in UNITS:
        return ""
    return format_quantity(quantity, unit)


def ingredient_state(ingredient: RecipeIngredient) -> IngredientState:
    if ingredient.lot_removed:
        return "removed"
    if ingredient.is_missing or ingredient.available_quantity is None:
        return "missing"
    if ingredient.available_quantity < ingredient.quantity:
        return "short"
    return "ok"


def ingredient_lines(recipe: Recipe) -> list[IngredientLine]:
    """Ingrédients dans l'ordre de la recette, avec ce qu'il y a en stock."""
    lines = []
    for ing in sorted(recipe.ingredients, key=lambda i: i.position):
        if recipe.status == "consumed":
            # Recette déjà préparée : le stock d'aujourd'hui n'a plus de sens (le lot a pu être
            # épuisé par la recette elle-même), on montre simplement ce qui a été utilisé.
            lines.append(
                IngredientLine(
                    ing.name,
                    _amount(ing.quantity, ing.unit),
                    "ok",
                    "Utilisé pour ce repas",
                    optional=ing.optional,
                    substitute=ing.substitute,
                )
            )
            continue
        state = ingredient_state(ing)
        if state == "removed":
            detail = "Retiré de l'inventaire depuis la création de la recette"
        elif state == "missing":
            detail = "Pas en stock"
        else:
            stock = _amount(ing.available_quantity, ing.unit)
            detail = f"En stock : {stock}" if state == "ok" else f"Seulement {stock} en stock"
        lines.append(
            IngredientLine(
                ing.name,
                _amount(ing.quantity, ing.unit),
                state,
                detail,
                optional=ing.optional,
                substitute=ing.substitute,
            )
        )
    return lines


@dataclass(frozen=True, slots=True)
class ConsumptionLine:
    name: str
    used: str
    remaining: str


def consumption_preview(recipe: Recipe) -> list[ConsumptionLine]:
    """Ce que « J'ai préparé ce repas » retirera de l'inventaire, avant confirmation."""
    preview = []
    for ing in sorted(recipe.ingredients, key=lambda i: i.position):
        if ingredient_state(ing) in {"missing", "removed"}:
            continue
        left = max((ing.available_quantity or 0) - ing.quantity, 0)
        remaining = f"reste {format_quantity(left, ing.unit)}" if left > 0 else "épuisé"
        preview.append(
            ConsumptionLine(ing.name, format_quantity(ing.quantity, ing.unit), remaining)
        )
    return preview


def removed_lots(recipe: Recipe) -> list[str]:
    """Ingrédients dont le lot a disparu depuis la création (recette non consommable)."""
    return [i.name for i in recipe.ingredients if i.lot_removed]


def has_shortage(recipe: Recipe) -> bool:
    """Un obligatoire manque ou son stock ne suffit pas : on peut compléter la liste.

    Les facultatifs ne vont jamais sur la liste (``from-recipe`` les ignore).
    """
    return any(not i.optional and ingredient_state(i) != "ok" for i in recipe.ingredients)


STATUS_LABELS: dict[str, tuple[str, str]] = {
    "proposed": ("Proposée", "blue"),
    "consumed": ("Préparée", "green"),
    "discarded": ("Écartée", "gray"),
}


# --- Origine de la génération -------------------------------------------------------------


def provider_label(info: GenerationInfo) -> str:
    """« Générée par claude-haiku-5-5 » ; « simulation » avec le LLM de développement."""
    if info.provider in {"fake", "mock"}:
        return "Mode simulation : réponse du LLM de développement, vérifiée par FridgeWise."
    model = info.provider.split("/", 1)[-1]
    return f"Générée par {model}, puis vérifiée par FridgeWise (inventaire et profil)."


# --- Plat ciblé -----------------------------------------------------------------------


def describe_line(line: TargetLine) -> str:
    """« Crème 35 %  200 ml » (sans quantité : le nom seul)."""
    amount = _amount(line.quantity, line.unit)
    return f"{line.name}{GAP}{amount}" if amount else line.name


def describe_need(need: ShoppingNeed) -> str:
    amount = _amount(need.quantity, need.unit)
    return f"{need.name}{GAP}{amount}" if amount else need.name


def needs_to_items(needs: Iterable[ShoppingNeed]) -> list[ShoppingItemCreate]:
    """Corps de ``POST /shopping-list`` ; une unité inattendue part sans quantité."""
    items = []
    for need in needs:
        if need.quantity > 0 and need.unit in UNITS:
            items.append(build_item(need.name, need.quantity, need.unit))
        else:
            items.append(build_item(need.name, None, None))
    return items
