"""Étape 3 : préférences alimentaires (filet de sécurité par mots-clés)."""

import pytest

from app.services.generation.dietary import (
    find_dietary_conflict,
    fold_ligatures,
    matches_any,
    unsupported_preferences,
)


def test_fold_ligatures():
    assert fold_ligatures("Bœuf, Œufs, æ") == "Boeuf, Oeufs, ae"


@pytest.mark.parametrize(("name", "terms", "hit"), [
    ("Bœuf haché", ["boeuf"], "boeuf"),       # contournement du bogue « œ »
    ("Boeuf haché", ["bœuf"], "bœuf"),
    ("Œufs brouillés", ["oeuf"], "oeuf"),
    ("Beurre d'arachide", ["arachides"], "arachides"),
    ("Riz", ["arachide"], None),
])
def test_matches_any(name, terms, hit):
    assert matches_any(name, terms) == hit


@pytest.mark.parametrize(("name", "prefs", "expected"), [
    ("Poulet grillé", ["végétarien"], ("végétarien", "poulet")),
    ("Bœuf haché", ["Végétarienne"], ("Végétarienne", "boeuf")),
    ("Saumon", ["pescétarien"], None),                      # poisson permis
    ("Saumon", ["végétarien"], ("végétarien", "saumon")),
    ("Fromage cheddar", ["végétalien"], ("végétalien", "fromage")),
    ("Œufs", ["vegan"], ("vegan", "oeuf")),
    ("Fromage cheddar", ["végétarien"], None),
    ("Lait d'avoine", ["sans lactose"], None),              # exception
    ("Lait de coco", ["végétalien"], None),
    ("Lait 2 %", ["sans lactose"], ("sans lactose", "lait")),
    ("Pâtes de blé", ["sans gluten"], ("sans gluten", "ble")),
    ("Pâtes alimentaires", ["sans gluten"], ("sans gluten", "pate")),
    ("Pâte de tomate", ["sans gluten"], None),              # exception
    ("Farine de riz", ["Sans  Gluten"], None),
    ("Jambon", ["sans porc"], ("sans porc", "jambon")),
    ("Laitue", ["sans lactose"], None),                     # mot entier seulement
    ("Poulet", [], None),
    ("Poulet", ["halal"], None),                            # non contrôlée ici
])
def test_find_dietary_conflict(name, prefs, expected):
    assert find_dietary_conflict(name, prefs) == expected


def test_unsupported_preferences():
    assert unsupported_preferences(["végétarien", "halal", " ", "Sans gluten", "keto"]) == ["halal", "keto"]
