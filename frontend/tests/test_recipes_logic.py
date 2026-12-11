"""Logique des écrans de génération (sans Streamlit)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from fridgewise_ui.contracts import GenerationInfo, Recipe, TargetResponse
from fridgewise_ui.recipes import (
    build_generate,
    build_target,
    consumption_preview,
    describe_line,
    generation_hint,
    has_shortage,
    ingredient_lines,
    needs_to_items,
    provider_label,
)


def _ingredient(position, name, quantity, unit, available, item="lot"):
    return {
        "id": f"i{position}", "position": position, "name": name, "quantity": quantity,
        "unit": unit, "inventory_item_id": None if available is None else item,
        "is_missing": available is None, "available_quantity": available,
    }  # fmt: skip


def _recipe(*ingredients) -> Recipe:
    return Recipe.model_validate(
        {
            "id": "r1", "title": "Test", "servings": 2, "prep_minutes": 10,
            "instructions": ["Cuire."], "status": "proposed",
            "created_at": "2026-12-01T12:00:00Z", "consumed_at": None,
            "ingredients": list(ingredients),
            "missing_count": sum(i["is_missing"] for i in ingredients), "can_consume": True,
        }
    )  # fmt: skip


RECIPE = _recipe(
    _ingredient(1, "Épinards", 100, "g", 100),
    _ingredient(0, "Œufs", 4, "unit", 12),
    _ingredient(2, "Lait", 500, "ml", 250),
    _ingredient(3, "Ciboulette", 10, "g", None),
)


def test_demande_contient_seulement_les_choix():
    assert build_generate(None, None).payload() == {}
    assert build_generate("diner", 30).payload() == {"meal_type": "diner", "available_minutes": 30}


def test_plat_vide_refuse():
    with pytest.raises(ValidationError):
        build_target("   ", None)
    assert build_target(" omelette ", 15).payload() == {"dish": "omelette", "available_minutes": 15}


def test_ingredients_dans_l_ordre_avec_leur_stock():
    lines = ingredient_lines(RECIPE)
    assert [line.name for line in lines] == ["Œufs", "Épinards", "Lait", "Ciboulette"]
    assert [line.state for line in lines] == ["ok", "ok", "short", "missing"]
    assert lines[0].detail == "En stock : 12 u."
    assert lines[2].detail == "Seulement 250 ml en stock"
    assert lines[3].detail == "Pas en stock"


def test_recapitulatif_de_preparation():
    preview = consumption_preview(RECIPE)
    assert [line.name for line in preview] == ["Œufs", "Épinards", "Lait"]  # pas la ciboulette
    assert (preview[0].used, preview[0].remaining) == ("4 u.", "reste 8 u.")
    assert preview[1].remaining == "épuisé"


def test_manque_de_stock_detecte():
    assert has_shortage(RECIPE)
    assert not has_shortage(_recipe(_ingredient(0, "Œufs", 4, "unit", 12)))


def test_conseil_selon_le_code():
    assert "autre type de repas" in generation_hint("generation_failed")
    assert "peut-être" in generation_hint("timeout")
    assert generation_hint("conflict") is None


def test_origine_de_la_generation_sans_les_tentatives():
    def info(provider):
        return GenerationInfo.model_validate(
            {"provider": provider, "prompt_version": "v2", "log_id": None, "attempts": []}
        )

    assert provider_label(info("fake")).startswith("Mode simulation")
    assert "claude-haiku-5-5" in provider_label(info("anthropic/claude-haiku-5-5"))


TARGET = TargetResponse.model_validate(
    {
        "complete": False, "recipe": None,
        "classification": {
            "available": [{"name": "Pâtes", "quantity": 200, "unit": "g",
                           "inventory_item_id": "x", "substitute": None}],
            "missing_required": [{"name": "Crème 35 %", "quantity": 200, "unit": "ml",
                                  "inventory_item_id": None, "substitute": None}],
            "missing_optional": [{"name": "Basilic", "quantity": 5, "unit": "g",
                                  "inventory_item_id": None, "substitute": "Persil séché"}],
        },
        "shopping_list": [{"name": "Crème 35 %", "quantity": 200, "unit": "ml"},
                          {"name": "Basilic", "quantity": 5, "unit": "g"},
                          {"name": "Sel", "quantity": 1, "unit": "pincée"}],
        "generation": {"provider": "fake", "prompt_version": "v2", "attempts": []},
    }
)  # fmt: skip


def test_lignes_et_articles_de_liste():
    assert describe_line(TARGET.classification.missing_required[0]) == "Crème 35 %\u2003200 ml"
    items = [item.payload() for item in needs_to_items(TARGET.shopping_list)]
    assert items[0] == {"name": "Crème 35 %", "quantity": 200.0, "unit": "ml"}
    assert items[2] == {"name": "Sel"}  # unité inconnue : nom seul, rien d'inventé


def test_recette_preparee_ne_montre_pas_le_stock_d_aujourd_hui():
    """Le lot épuisé par la recette elle-même ne doit pas apparaître « retiré » ou « manquant »."""
    data = RECIPE.model_dump(mode="json")
    data["status"] = "consumed"
    data["consumed_at"] = "2026-12-10T12:00:00Z"
    data["ingredients"][2]["lot_removed"] = True
    data["ingredients"][3]["is_missing"] = True
    lines = ingredient_lines(Recipe.model_validate(data))
    assert {line.state for line in lines} == {"ok"}
    assert {line.detail for line in lines} == {"Utilisé pour ce repas"}
