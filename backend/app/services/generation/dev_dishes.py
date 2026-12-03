"""Recettes du « LLM » de développement en mode /target (LLM_PROVIDER=fake).

Quelques plats courants, reconnus par mots-clés dans le plat demandé. Quantités pour
UNE portion, multipliées ensuite par le nombre de portions. Les noms sont choisis pour
correspondre aux lots du compte démo (« Pâtes » -> « Pâtes penne », « Poulet » ->
« Poitrine de poulet ») et pour laisser de vrais manquants (crème, lait de coco…),
afin que `complete: false` et la liste d'épicerie se voient en démo.

Un plat inconnu donne une recette générique : son mot principal comme ingrédient
obligatoire, et un oignon facultatif.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DevIngredient:
    nom: str
    quantite: float          # pour une portion
    unite: str               # g, ml ou unit
    obligatoire: bool = True
    substitut: str | None = None


@dataclass(frozen=True)
class DevDish:
    mots_cles: tuple[str, ...]   # tous présents dans le plat demandé (mots normalisés)
    temps_min: int
    ingredients: tuple[DevIngredient, ...]
    etapes: tuple[str, ...]


I = DevIngredient

DISHES: tuple[DevDish, ...] = (
    DevDish(("omelette",), 10, (
        I("Oeufs", 3, "unit"),
        I("Fromage", 30, "g", False, "Lait"),
        I("Épinards", 40, "g", False),
    ), ("Battre les oeufs.", "Cuire à la poêle à feu moyen.", "Garnir, plier et servir.")),
    DevDish(("pate", "creme"), 20, (
        I("Pâtes", 120, "g"),
        I("Crème 35 %", 100, "ml", True, "Lait 2 % épaissi à la farine"),
        I("Fromage", 30, "g", False),
        I("Champignons", 60, "g", False),
    ), ("Cuire les pâtes.", "Chauffer la crème avec le fromage.", "Mélanger et servir.")),
    DevDish(("carbonara",), 20, (
        I("Pâtes", 120, "g"),
        I("Oeufs", 1, "unit"),
        I("Lardons", 60, "g", True, "Poitrine de poulet en dés"),
        I("Parmesan", 25, "g", False, "Fromage cheddar"),
    ), ("Cuire les pâtes.", "Dorer les lardons.", "Hors du feu, lier avec les oeufs et le fromage.")),
    DevDish(("quiche",), 45, (
        I("Pâte brisée", 0.5, "unit"),
        I("Oeufs", 1.5, "unit"),
        I("Lait", 100, "ml"),
        I("Fromage", 40, "g", False),
        I("Épinards", 50, "g", False),
    ), ("Foncer le moule avec la pâte.", "Battre oeufs et lait, ajouter la garniture.", "Cuire 35 minutes à 190 °C.")),
    DevDish(("curry",), 30, (
        I("Poulet", 150, "g"),
        I("Riz", 80, "g"),
        I("Lait de coco", 100, "ml"),
        I("Pâte de curry", 15, "g", True, "Poudre de curry"),
        I("Poivron", 0.5, "unit", False),
    ), ("Cuire le riz.", "Saisir le poulet, ajouter la pâte de curry.", "Verser le lait de coco et mijoter 15 minutes.")),
    DevDish(("riz", "frit"), 20, (
        I("Riz", 80, "g"),
        I("Oeufs", 1, "unit"),
        I("Sauce soya", 15, "ml", True, "Sel"),
        I("Poivron", 0.5, "unit", False),
    ), ("Cuire le riz la veille ou le refroidir.", "Sauter le riz avec les légumes.", "Ajouter l'oeuf brouillé et la sauce soya.")),
    DevDish(("soupe", "tomate"), 25, (
        I("Tomates", 300, "ml"),
        I("Oignon", 0.5, "unit"),
        I("Bouillon de légumes", 150, "ml", True, "Eau et sel"),
        I("Crème 35 %", 30, "ml", False, "Lait"),
    ), ("Faire revenir l'oignon.", "Ajouter tomates et bouillon, mijoter 15 minutes.", "Mixer et servir.")),
    DevDish(("crepe",), 20, (
        I("Farine", 60, "g"),
        I("Oeufs", 1, "unit"),
        I("Lait", 125, "ml"),
        I("Beurre", 10, "g", False, "Huile"),
    ), ("Mélanger farine, oeufs et lait.", "Laisser reposer 10 minutes.", "Cuire à la poêle chaude.")),
    DevDish(("pizza",), 25, (
        I("Pâte à pizza", 0.5, "unit"),
        I("Tomates", 100, "ml"),
        I("Fromage", 80, "g"),
        I("Poivron", 0.5, "unit", False),
    ), ("Étaler la pâte.", "Garnir de tomates, de fromage et de poivron.", "Cuire 12 minutes à 230 °C.")),
    DevDish(("salade",), 10, (
        I("Laitue", 0.5, "unit"),
        I("Poivron", 0.5, "unit", False),
        I("Fromage", 30, "g", False),
        I("Vinaigrette", 20, "ml", True, "Huile et vinaigre"),
    ), ("Laver et couper les légumes.", "Ajouter la vinaigrette.", "Mélanger et servir.")),
    DevDish(("chili",), 40, (
        I("Boeuf haché", 150, "g", True, "Poitrine de poulet hachée"),
        I("Haricots rouges", 120, "g"),
        I("Tomates", 200, "ml"),
        I("Poivron", 0.5, "unit", False),
    ), ("Dorer la viande.", "Ajouter tomates, haricots et poivron.", "Mijoter 25 minutes.")),
)

GENERIC_STEPS = ("Préparer et couper les ingrédients.", "Cuire à feu moyen 15 minutes.", "Servir chaud.")
GENERIC_TIME = 25
