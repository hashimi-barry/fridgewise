"""Validateur déterministe d'une recette proposée par le LLM.

Le LLM propose, le logiciel vérifie et décide. Aucune règle n'est laissée au LLM :

  (a) chaque ingrédient « disponible » a un item_id du stock de l'utilisateur, d'un lot non périmé
  (b) après conversion, quantité demandée <= stock du lot (cumulée si le lot sert deux fois)
      -> (a) et (b) : check_stock() du membre 2 (app/services/recipes.py), réutilisée
  (c) unités : converties par normalize_quantity() ; unité inconnue refusée ;
      même unité canonique que le lot (check_stock)
  (d) aucun manquant_obligatoire hors du mode ciblé (/target)
  (e) aucun ingrédient exclu par le profil -> find_excluded_ingredients() du membre 2,
      appliquée au nom de l'ingrédient, au nom du lot lié et au substitut ;
      préférences alimentaires -> dietary.py (filet de sécurité) ;
      temps de préparation <= min(temps max du profil, temps disponible)
  + type de repas conforme à la demande ; cohérence statut / item_id
  + classement vérifié contre le stock : un ingrédient « manquant » ne doit pas être en stock

Sortie : liste d'erreurs {field, code, message} (champs du JSON du LLM, pour qu'il
puisse se corriger), et, si tout est valide, le corps exact de POST /recipes
(RecipeCreate du membre 2) avec la sortie du LLM dans llm_payload.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationError

from app.schemas.generation import IngredientStatus, LLMRecipe, MealType
from app.schemas.recipes import RecipeCreate
from app.services.generation.dietary import find_dietary_conflict, matches_any
from app.services.recipes import check_stock
from app.services.units import Unit, normalize_quantity, parse_unit

Mode = Literal["generate", "suggestion", "target"]
Problem = dict[str, str]

# Champs de check_stock (vocabulaire de POST /recipes) -> champs du JSON du LLM
_FIELD_NAMES = {"inventory_item_id": "item_id", "quantity": "quantite", "unit": "unite", "name": "nom"}


def _problem(field_: str, code: str, message: str) -> Problem:
    return {"field": field_, "code": code, "message": message}


@dataclass(frozen=True)
class StockLot:
    id: UUID
    name: str
    quantity: Decimal
    unit: Unit
    # Informations pour le prompt (pas pour les règles) : champs calculés de GET /inventory
    category: str | None = None
    days_until_expiry: int | None = None
    expiry_status: str | None = None  # expired / expiring_soon / ok / unknown

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> StockLot:
        category = row.get("category")
        return cls(
            id=UUID(str(row["id"])),
            name=str(row["name"]),
            quantity=Decimal(str(row["quantity"])),
            unit=Unit(str(row["unit"])),
            category=str(category) if category is not None else None,
            days_until_expiry=row.get("days_until_expiry"),
            expiry_status=row.get("expiry_status"),
        )


@dataclass(frozen=True)
class GenerationContext:
    """Tout ce que le validateur sait de l'utilisateur (lu par le routeur, en lecture seule)."""

    stock: Mapping[UUID, StockLot]
    excluded_ingredients: tuple[str, ...] = ()
    dietary_preferences: tuple[str, ...] = ()
    max_prep_minutes: int | None = None
    available_minutes: int | None = None
    household_size: int = 1
    meal_type: MealType | None = None
    mode: Mode = "generate"
    dish: str | None = None  # plat demandé en mode ciblé (texte de l'utilisateur : donnée, pas instruction)

    @classmethod
    def build(
        cls,
        inventory: Iterable[Mapping[str, Any]],
        profile: Mapping[str, Any] | None,
        *,
        mode: Mode,
        meal_type: MealType | None = None,
        available_minutes: int | None = None,
        dish: str | None = None,
    ) -> GenerationContext:
        """`inventory` = éléments de GET /inventory (InventoryItem, avec days_until_expiry et
        expiry_status), déjà triés par péremption : l'ordre est conservé jusqu'au prompt.
        `profile` = ligne de GET /profile."""
        stock = {}
        for row in inventory:
            lot = StockLot.from_row(row)
            stock[lot.id] = lot
        profile = profile or {}
        return cls(
            stock=stock,
            excluded_ingredients=tuple(profile.get("excluded_ingredients") or ()),
            dietary_preferences=tuple(profile.get("dietary_preferences") or ()),
            max_prep_minutes=profile.get("max_prep_minutes"),
            available_minutes=available_minutes,
            household_size=profile.get("household_size") or 1,
            meal_type=meal_type,
            mode=mode,
            dish=dish,
        )

    @property
    def time_limit(self) -> int | None:
        limits = [m for m in (self.max_prep_minutes, self.available_minutes) if m]
        return min(limits) if limits else None


@dataclass
class CheckedIngredient:
    """Un ingrédient après contrôle (quantité convertie, lot résolu)."""

    index: int
    name: str
    status: IngredientStatus
    quantity: Decimal | None
    unit: Unit | None
    item_id: UUID | None
    lot: StockLot | None
    substitute: str | None


@dataclass
class ValidationResult:
    errors: list[Problem] = field(default_factory=list)
    ingredients: list[CheckedIngredient] = field(default_factory=list)
    # Corps de POST /recipes ; None si erreurs, ou si des obligatoires manquent (/target)
    recipe_create: RecipeCreate | None = None

    @property
    def accepted(self) -> bool:
        return not self.errors

    @property
    def missing_required(self) -> list[CheckedIngredient]:
        return [i for i in self.ingredients if i.status is IngredientStatus.manquant_obligatoire]


def _check_ingredient(index: int, ing: Any, ctx: GenerationContext, errors: list[Problem]) -> CheckedIngredient:
    f = f"ingredients.{index}"
    quantity: Decimal | None = None
    unit: Unit | None = None
    item_id: UUID | None = None

    # (c) unité connue, quantité valide, conversion en g / ml / unit
    try:
        parse_unit(ing.unite)
    except ValueError as exc:
        errors.append(_problem(f"{f}.unite", "unknown_unit", f"« {ing.nom} » : {exc}"))
    else:
        try:
            quantity, unit = normalize_quantity(ing.quantite, ing.unite)
        except ValueError as exc:
            errors.append(_problem(f"{f}.quantite", "invalid_quantity", f"« {ing.nom} » : {exc}"))

    # Cohérence statut / item_id
    if ing.statut is IngredientStatus.disponible:
        if ing.item_id is None:
            errors.append(_problem(f"{f}.item_id", "missing_item_id",
                                   f"« {ing.nom} » est « disponible » : item_id du lot de l'inventaire obligatoire"))
        else:
            try:
                item_id = UUID(ing.item_id)
            except ValueError:
                errors.append(_problem(f"{f}.item_id", "item_not_found",
                                       f"« {ing.nom} » : item_id « {ing.item_id} » absent de l'inventaire fourni"))
        # Lot périmé : interdit par le prompt, refusé ici (le LLM ne décide pas)
        lot = ctx.stock.get(item_id) if item_id else None
        if lot is not None and lot.expiry_status == "expired":
            errors.append(_problem(f"{f}.item_id", "expired_item",
                                   f"« {ing.nom} » : le lot « {lot.name} » (item_id {lot.id}) est périmé ; "
                                   "ne pas l'utiliser"))
    elif ing.item_id is not None:
        errors.append(_problem(f"{f}.item_id", "unexpected_item_id",
                               f"« {ing.nom} » est « {ing.statut.value} » : item_id doit être null "
                               "(s'il est en stock, utiliser le statut « disponible »)"))

    # (d) manquant obligatoire réservé au mode ciblé
    if ing.statut is IngredientStatus.manquant_obligatoire and ctx.mode != "target":
        errors.append(_problem(f"{f}.statut", "missing_required_not_allowed",
                               f"« {ing.nom} » : en repas suggéré, seuls les aliments du stock sont permis "
                               "(manquant_facultatif accepté, avec un substitut si possible)"))

    return CheckedIngredient(index, ing.nom, ing.statut, quantity, unit, item_id,
                             ctx.stock.get(item_id) if item_id else None, ing.substitut)


def _check_stock(checked: list[CheckedIngredient], ctx: GenerationContext) -> list[Problem]:
    """(a) et (b) avec check_stock du membre 2. Les indices restent alignés sur le JSON du LLM."""
    lines = [
        {"name": c.name, "quantity": c.quantity, "unit": c.unit,
         # None = ignoré par check_stock (manquant, ou déjà en erreur de quantité / unité)
         "inventory_item_id": c.item_id if c.quantity is not None else None}
        for c in checked
    ]
    stock = {lot.id: {"quantity": lot.quantity, "unit": lot.unit.value} for lot in ctx.stock.values()}
    problems = check_stock(lines, stock)
    for p in problems:
        prefix, _, name = p["field"].rpartition(".")
        p["field"] = f"{prefix}.{_FIELD_NAMES.get(name, name)}"
    return problems


def _check_restrictions(c: CheckedIngredient, ctx: GenerationContext) -> list[Problem]:
    """(e) exclusions et préférences sur le nom, le lot lié et le substitut."""
    f = f"ingredients.{c.index}"
    sources = [(f"{f}.nom", c.name, "")]
    if c.lot is not None:
        sources.append((f"{f}.item_id", c.lot.name, " (lot de l'inventaire)"))
    if c.substitute:
        sources.append((f"{f}.substitut", c.substitute, " (substitut)"))

    problems = []
    for field_, text, where in sources:
        term = matches_any(text, ctx.excluded_ingredients)
        if term:
            problems.append(_problem(field_, "excluded_ingredient",
                                     f"« {text} »{where} contient un ingrédient exclu par l'utilisateur (« {term} ») ; "
                                     "éviter aussi ses synonymes et dérivés"))
            continue
        conflict = find_dietary_conflict(text, ctx.dietary_preferences)
        if conflict:
            problems.append(_problem(field_, "dietary_conflict",
                                     f"« {text} »{where} ne respecte pas la préférence « {conflict[0]} » (« {conflict[1]} »)"))
    return problems


def _check_classification(c: CheckedIngredient, ctx: GenerationContext) -> list[Problem]:
    """Un ingrédient déclaré manquant ne doit pas être en stock (classement vérifié contre le stock réel).

    Lot correspondant = tous les mots du nom de l'ingrédient sont dans le nom du lot
    (« Oeufs » -> lot « Oeufs bio » ; mais « Lait de coco » ne correspond pas au lot « Lait 2 % »),
    même unité, non périmé, et quantité totale des lots correspondants suffisante.
    Un lot insuffisant ou périmé laisse l'ingrédient légitimement manquant.
    """
    if c.status is IngredientStatus.disponible or c.quantity is None or c.unit is None:
        return []
    lots = [lot for lot in ctx.stock.values()
            if lot.unit is c.unit and lot.expiry_status != "expired" and matches_any(lot.name, [c.name])]
    if not lots or sum(lot.quantity for lot in lots) < c.quantity:
        return []
    listing = ", ".join(f"« {lot.name} » (item_id {lot.id}, {lot.quantity} {lot.unit.value})" for lot in lots)
    return [_problem(f"ingredients.{c.index}.statut", "available_in_stock",
                     f"« {c.name} » est déclaré « {c.status.value} » mais il est en stock : {listing}. "
                     "Utiliser le statut « disponible » avec cet item_id")]


def _to_recipe_create(recipe: LLMRecipe, checked: list[CheckedIngredient], payload: dict[str, Any] | None,
                      ctx: GenerationContext) -> RecipeCreate:
    return RecipeCreate.model_validate({
        "title": recipe.titre,
        "servings": ctx.household_size,
        "prep_minutes": recipe.temps_min,
        "instructions": recipe.etapes,
        "ingredients": [
            {"name": c.name, "quantity": c.quantity, "unit": c.unit.value,
             # manquant (obligatoire ou facultatif) -> null : ignoré par /consume
             "inventory_item_id": c.item_id if c.status is IngredientStatus.disponible else None,
             # B2 (membre 2) : statut et substitut gardés dans la recette enregistrée
             "optional": c.status is IngredientStatus.manquant_facultatif,
             "substitute": c.substitute}
            for c in checked
        ],
        "justification": recipe.justification,  # B1 (membre 2)
        "llm_payload": payload,
    })


def validate_recipe(recipe: LLMRecipe, ctx: GenerationContext, payload: dict[str, Any] | None = None) -> ValidationResult:
    """Applique toutes les règles. `payload` = JSON décodé du LLM, conservé dans llm_payload."""
    errors: list[Problem] = []

    if ctx.meal_type is not None and recipe.type_repas is not ctx.meal_type:
        errors.append(_problem("type_repas", "wrong_meal_type",
                               f"Type de repas demandé : « {ctx.meal_type.value} » (reçu « {recipe.type_repas.value} »)"))

    limit = ctx.time_limit
    if limit is not None and recipe.temps_min > limit:
        errors.append(_problem("temps_min", "too_long",
                               f"{recipe.temps_min} min de préparation, maximum {limit} min"))

    checked = [_check_ingredient(i, ing, ctx, errors) for i, ing in enumerate(recipe.ingredients)]
    errors += _check_stock(checked, ctx)
    for c in checked:
        errors += _check_restrictions(c, ctx)
        errors += _check_classification(c, ctx)

    result = ValidationResult(errors=errors, ingredients=checked)
    if errors or result.missing_required:
        return result  # /target incomplet : pas de recette à enregistrer, mais aucune erreur

    try:
        result.recipe_create = _to_recipe_create(recipe, checked, payload, ctx)
    except ValidationError as exc:  # ex. llm_payload > 64 Ko
        result.errors = [_problem(".".join(str(p) for p in e["loc"]) or "recette", "invalid_recipe_format", e["msg"])
                         for e in exc.errors()]
    return result
