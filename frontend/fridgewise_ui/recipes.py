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
    TargetResponse,
)
from fridgewise_ui.contracts.common import UNITS
from fridgewise_ui.design.tokens import format_quantity
from fridgewise_ui.shopping import build_item

MEAL_LABELS: dict[str, str] = {
    "dejeuner": "Déjeuner",
    "diner": "Dîner",
    "souper": "Souper",
    "collation": "Collation",
}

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

IngredientState = Literal["ok", "short", "missing"]


@dataclass(frozen=True, slots=True)
class IngredientLine:
    name: str
    amount: str
    state: IngredientState
    detail: str


def _amount(quantity: float | None, unit: str | None) -> str:
    if quantity is None or unit not in UNITS:
        return ""
    return format_quantity(quantity, unit)


def ingredient_state(ingredient: RecipeIngredient) -> IngredientState:
    if ingredient.is_missing or ingredient.available_quantity is None:
        return "missing"
    if ingredient.available_quantity < ingredient.quantity:
        return "short"
    return "ok"


def ingredient_lines(recipe: Recipe) -> list[IngredientLine]:
    """Ingrédients dans l'ordre de la recette, avec ce qu'il y a en stock."""
    lines = []
    for ing in sorted(recipe.ingredients, key=lambda i: i.position):
        state = ingredient_state(ing)
        if state == "missing":
            detail = "Pas en stock"
        else:
            stock = _amount(ing.available_quantity, ing.unit)
            detail = f"En stock : {stock}" if state == "ok" else f"Seulement {stock} en stock"
        lines.append(IngredientLine(ing.name, _amount(ing.quantity, ing.unit), state, detail))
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
        if ingredient_state(ing) == "missing":
            continue
        left = max((ing.available_quantity or 0) - ing.quantity, 0)
        remaining = f"reste {format_quantity(left, ing.unit)}" if left > 0 else "épuisé"
        preview.append(
            ConsumptionLine(ing.name, format_quantity(ing.quantity, ing.unit), remaining)
        )
    return preview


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


# --- Trace de génération -------------------------------------------------------------


def trace_summary(info: GenerationInfo) -> str:
    count = len(info.attempts)
    plural = "s" if count > 1 else ""
    return (
        f"{count} tentative{plural} · fournisseur « {info.provider} » "
        f"· prompt {info.prompt_version}"
    )


def attempt_lines(info: GenerationInfo) -> list[str]:
    """Une ligne par tentative : acceptée, ou refusée avec les erreurs du validateur."""
    lines = []
    for attempt in info.attempts:
        if attempt.accepted:
            lines.append(f"Tentative {attempt.attempt} : acceptée par le validateur")
            continue
        reasons = [str(e.get("message") or e.get("code") or "") for e in attempt.errors]
        reasons = [r for r in reasons if r][:3]
        suffix = f" ({' ; '.join(reasons)})" if reasons else ""
        lines.append(f"Tentative {attempt.attempt} : refusée{suffix}")
    return lines


# --- Plat ciblé -----------------------------------------------------------------------


def describe_line(line: TargetLine) -> str:
    """« Crème 35 % — 200 ml » (sans quantité : le nom seul)."""
    amount = _amount(line.quantity, line.unit)
    return f"{line.name} — {amount}" if amount else line.name


def describe_need(need: ShoppingNeed) -> str:
    amount = _amount(need.quantity, need.unit)
    return f"{need.name} — {amount}" if amount else need.name


def default_needs(result: TargetResponse) -> list[int]:
    """Articles cochés d'office : les manquants obligatoires (décision d'équipe)."""
    required = {line.name.strip().lower() for line in result.classification.missing_required}
    return [
        n for n, need in enumerate(result.shopping_list) if need.name.strip().lower() in required
    ]


def needs_to_items(needs: Iterable[ShoppingNeed]) -> list[ShoppingItemCreate]:
    """Corps de ``POST /shopping-list`` ; une unité inattendue part sans quantité."""
    items = []
    for need in needs:
        if need.quantity > 0 and need.unit in UNITS:
            items.append(build_item(need.name, need.quantity, need.unit))
        else:
            items.append(build_item(need.name, None, None))
    return items
