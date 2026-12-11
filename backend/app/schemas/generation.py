"""Schémas du module de génération (membre 4).

LLMRecipe = ce que le LLM doit produire (clés françaises, imposées par le prompt).
Le schéma ne contrôle que la FORME : les règles métier (stock, unités, exclusions,
temps…) sont dans app/services/generation/validator.py, et la recette validée est
convertie dans le corps de POST /recipes (app.schemas.recipes.RecipeCreate, membre 2).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Step = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class MealType(StrEnum):
    # Usage québécois : déjeuner = matin, dîner = midi, souper = soir
    dejeuner = "dejeuner"
    diner = "diner"
    souper = "souper"
    collation = "collation"


class IngredientStatus(StrEnum):
    disponible = "disponible"
    manquant_obligatoire = "manquant_obligatoire"
    manquant_facultatif = "manquant_facultatif"


class LLMIngredient(BaseModel):
    # Champs en trop ignorés : un LLM bavard ne doit pas faire échouer une recette correcte
    model_config = ConfigDict(extra="ignore")

    # Chaîne (pas UUID) : un identifiant inventé est signalé par le validateur
    # avec un message clair (item_not_found), renvoyé au LLM pour régénération.
    item_id: str | None = None
    nom: Text
    # Quantité et unité libres ici : converties et contrôlées par normalize_quantity()
    quantite: float | int | str
    unite: str = Field(min_length=1, max_length=30)
    statut: IngredientStatus
    substitut: Text | None = None


class LLMRecipe(BaseModel):
    model_config = ConfigDict(extra="ignore")

    titre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    type_repas: MealType
    temps_min: int = Field(ge=1, le=1440)
    ingredients: list[LLMIngredient] = Field(min_length=1, max_length=50)
    etapes: list[Step] = Field(min_length=1, max_length=50)
    justification: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
