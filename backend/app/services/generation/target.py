"""Mode plat ciblé (/target) : classement des ingrédients et liste d'épicerie.

Le classement vient du LLM mais a déjà été vérifié contre le stock réel par le
validateur (lot existant, quantité suffisante, même unité, aucun « manquant » qui
serait en stock). Ce module ne fait que présenter le résultat :
- complete = tous les ingrédients obligatoires sont en stock -> recipe_create
  (corps de POST /recipes) à enregistrer ;
- sinon rien à enregistrer : classement, substituts et liste d'épicerie à afficher.

La liste d'épicerie est calculée par shopping_needs (app/services/shopping.py,
membre 2), la même fonction que POST /shopping-list/from-recipe/{recipe_id} :
ici seulement pour l'affichage, rien n'est ajouté à la liste.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.generation import IngredientStatus
from app.schemas.recipes import RecipeCreate
from app.services.generation.validator import CheckedIngredient, GenerationContext, ValidationResult
from app.services.shopping import shopping_needs

_GROUPS = {
    IngredientStatus.disponible: "available",
    IngredientStatus.manquant_obligatoire: "missing_required",
    IngredientStatus.manquant_facultatif: "missing_optional",
}


@dataclass
class TargetOutcome:
    complete: bool
    recipe_create: RecipeCreate | None
    # {"available": [...], "missing_required": [...], "missing_optional": [...]}
    classification: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    shopping_list: list[dict[str, Any]] = field(default_factory=list)


def _line(c: CheckedIngredient) -> dict[str, Any]:
    return {"name": c.name, "quantity": c.quantity, "unit": c.unit.value if c.unit else None,
            "inventory_item_id": c.item_id if c.status is IngredientStatus.disponible else None,
            "substitute": c.substitute}


def shopping_rows(ingredients: list[CheckedIngredient], ctx: GenerationContext) -> list[dict[str, Any]]:
    """Ingrédients au format attendu par shopping_needs (lot lié + son stock actuel)."""
    rows = []
    for c in ingredients:
        lot = ctx.stock.get(c.item_id) if c.status is IngredientStatus.disponible and c.item_id else None
        rows.append({
            "name": c.name, "quantity": c.quantity, "unit": c.unit.value,
            "inventory_item_id": lot.id if lot else None,
            "stock_quantity": lot.quantity if lot else None,
            "stock_unit": lot.unit.value if lot else None,
            # Facultatif : pas dans la liste d'épicerie (membre 2, décision du 2 décembre)
            "optional": c.status is IngredientStatus.manquant_facultatif,
        })
    return rows


def target_outcome(validation: ValidationResult, ctx: GenerationContext) -> TargetOutcome:
    """À appeler sur la validation ACCEPTÉE (GenerationResult.validation) d'une génération en mode target."""
    if not validation.accepted:
        raise ValueError("target_outcome attend une recette acceptée par le validateur")

    classification: dict[str, list[dict[str, Any]]] = {group: [] for group in _GROUPS.values()}
    for c in validation.ingredients:
        classification[_GROUPS[c.status]].append(_line(c))

    return TargetOutcome(
        complete=not validation.missing_required,
        recipe_create=validation.recipe_create,
        classification=classification,
        shopping_list=shopping_needs(shopping_rows(validation.ingredients, ctx)),
    )
