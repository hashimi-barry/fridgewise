"""« LLM » de développement (LLM_PROVIDER=fake) : recette fabriquée à partir des données.

Aucun appel réseau. Il ne sert qu'à faire tourner l'API et le frontend sans clé :
- prend jusqu'à 3 aliments de l'inventaire, dans l'ordre (déjà trié par péremption),
  en sautant les aliments périmés ;
- ne lit PAS les exclusions ni les préférences : c'est le validateur qui les fait
  respecter. Lors d'une régénération, il retire les ingrédients cités dans les erreurs,
  ce qui montre la boucle de régénération en action.

Mode /target (le bloc contient `plat`) : recette du plat demandé (dev_dishes.py),
chaque ingrédient lié à un lot du stock s'il y en a assez, sinon déclaré manquant
(obligatoire ou facultatif) : `complete: false` et la liste d'épicerie se voient en démo.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.services.generation.dev_dishes import DISHES, GENERIC_STEPS, GENERIC_TIME, DevDish, DevIngredient
from app.services.generation.dietary import matches_any
from app.services.generation.prompts import read_data
from app.services.llm.client import Message

_INDEX = re.compile(r"ingredients\.(\d+)\.")
_WORD = re.compile(r"[^\W\d_]+")
_STOPWORDS = {"les", "des", "aux", "avec", "sans", "une", "pour", "maison", "sur", "par"}
_PORTION = {"g": 100, "ml": 150, "unit": 1}


def _rejected_names(messages: list[Message]) -> set[str]:
    """Noms des ingrédients cités dans les erreurs des tentatives précédentes."""
    names: set[str] = set()
    for i, message in enumerate(messages):
        if message["role"] != "assistant" or i + 1 >= len(messages):
            continue
        try:
            previous = json.loads(message["content"])["ingredients"]
        except (ValueError, KeyError, TypeError):
            continue
        for index in _INDEX.findall(messages[i + 1]["content"]):
            if int(index) < len(previous):
                names.add(previous[int(index)].get("nom", ""))
    return names


def _choose_dish(plat: str) -> DevDish | None:
    """Plat connu dont tous les mots-clés sont dans la demande ; le plus précis gagne."""
    matches = [d for d in DISHES if matches_any(plat, [" ".join(d.mots_cles)])]
    return max(matches, key=lambda d: len(d.mots_cles), default=None)


def _generic_dish(plat: str, inventaire: list[dict[str, Any]]) -> DevDish:
    """Plat inconnu : les mots du plat trouvés dans le stock, le mot principal sinon."""
    words = [w for w in _WORD.findall(plat) if len(w) > 2 and w.lower() not in _STOPWORDS]
    in_stock = [w for w in words if any(matches_any(lot["nom"], [w]) for lot in inventaire)]
    ingredients = [DevIngredient(w.capitalize(), 100, _unit_of(w, inventaire)) for w in in_stock]
    missing = [w for w in words if w not in in_stock]
    if missing:
        ingredients.append(DevIngredient(max(missing, key=len).capitalize(), 150, "g"))
    ingredients.append(DevIngredient("Oignon", 0.5, "unit", obligatoire=False))
    return DevDish((), GENERIC_TIME, tuple(ingredients), GENERIC_STEPS)


def _unit_of(word: str, inventaire: list[dict[str, Any]]) -> str:
    return next(lot["unite"] for lot in inventaire if matches_any(lot["nom"], [word]))


def _resolve(ing: DevIngredient, portions: int, inventaire: list[dict[str, Any]],
             used: dict[str, float]) -> dict[str, Any]:
    """Lot du stock pour cet ingrédient (même règle que le validateur), sinon manquant.

    Lot correspondant : tous les mots de l'ingrédient dans le nom du lot, même unité, non périmé.
    Si aucun lot ne suffit seul mais que plusieurs lots suffisent ensemble, le validateur
    refuserait « manquant » (available_in_stock) : on prend alors le plus gros lot, en entier.
    """
    quantity = round(ing.quantite * portions, 2)
    lots = [lot for lot in inventaire
            if lot["unite"] == ing.unite and lot.get("statut_peremption") != "expired"
            and matches_any(lot["nom"], [ing.nom])]
    left = {lot["item_id"]: float(lot["quantite"]) - used.get(lot["item_id"], 0) for lot in lots}
    lot = next((lot for lot in lots if left[lot["item_id"]] >= quantity), None)
    if lot is None and sum(float(lot["quantite"]) for lot in lots) >= quantity:
        biggest = max(lots, key=lambda candidate: left[candidate["item_id"]])
        if left[biggest["item_id"]] > 0:
            lot, quantity = biggest, left[biggest["item_id"]]
    if lot is not None:
        used[lot["item_id"]] = used.get(lot["item_id"], 0) + quantity
        return {"item_id": lot["item_id"], "nom": lot["nom"], "quantite": quantity, "unite": lot["unite"],
                "statut": "disponible", "substitut": None}
    return {"item_id": None, "nom": ing.nom, "quantite": quantity, "unite": ing.unite,
            "statut": "manquant_obligatoire" if ing.obligatoire else "manquant_facultatif",
            "substitut": ing.substitut}


def _target_recipe(plat: str, data: dict[str, Any], rejected: set[str], portions: int) -> dict[str, Any]:
    demande: dict[str, Any] = data.get("demande", {})
    inventaire: list[dict[str, Any]] = data.get("inventaire", [])
    dish = _choose_dish(plat) or _generic_dish(plat, inventaire)

    used: dict[str, float] = {}
    ingredients = [line for line in (_resolve(i, portions, inventaire, used) for i in dish.ingredients)
                   if line["nom"] not in rejected]
    missing = [i["nom"] for i in ingredients if i["statut"] == "manquant_obligatoire"]
    return {
        "titre": plat,
        "type_repas": demande.get("type_repas", "souper"),
        "temps_min": min(dish.temps_min, demande.get("temps_max_minutes") or dish.temps_min),
        "ingredients": ingredients,
        "etapes": list(dish.etapes),
        "justification": (f"À acheter pour faire ce plat : {', '.join(missing)} (simulation sans LLM)." if missing
                          else "Tout est en stock pour ce plat (simulation sans LLM)."),
    }


def dev_responder(messages: list[Message]) -> str:
    data = read_data(messages) or {}
    demande: dict[str, Any] = data.get("demande", {})
    rejected = _rejected_names(messages)
    portions = int(demande.get("portions") or 1)

    if demande.get("plat"):  # mode /target (B5) : un résultat en rapport avec le plat demandé
        return json.dumps(_target_recipe(demande["plat"], data, rejected, portions), ensure_ascii=False)

    chosen, soon = [], []
    for lot in data.get("inventaire", []):
        if lot.get("statut_peremption") == "expired" or lot["nom"] in rejected:
            continue
        quantity = min(float(lot["quantite"]), _PORTION.get(lot["unite"], 1) * portions)
        chosen.append({"item_id": lot["item_id"], "nom": lot["nom"], "quantite": quantity,
                       "unite": lot["unite"], "statut": "disponible", "substitut": None})
        if lot.get("statut_peremption") == "expiring_soon":
            soon.append(lot["nom"])
        if len(chosen) == 3:
            break
    plat = demande.get("plat")
    recipe = {
        "titre": f"{plat} maison" if plat else "Poêlée " + " et ".join(c["nom"] for c in chosen[:2]),
        "type_repas": demande.get("type_repas", "souper"),
        "temps_min": min(20, demande.get("temps_max_minutes") or 20),
        "ingredients": chosen,
        "etapes": ["Préparer et couper les ingrédients.", "Cuire à feu moyen 10 minutes.", "Servir chaud."],
        "justification": ("Utilise en priorité " + ", ".join(soon) + ", qui périment bientôt.") if soon
                         else "Recette simple avec les aliments disponibles (simulation sans LLM).",
    }
    return json.dumps(recipe, ensure_ascii=False)
