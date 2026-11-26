"""« LLM » de développement (LLM_PROVIDER=fake) : recette fabriquée à partir des données.

Aucun appel réseau. Il ne sert qu'à faire tourner l'API et le frontend sans clé :
- prend jusqu'à 3 aliments de l'inventaire, dans l'ordre (déjà trié par péremption),
  en sautant les aliments périmés ;
- ne lit PAS les exclusions ni les préférences : c'est le validateur qui les fait
  respecter. Lors d'une régénération, il retire les ingrédients cités dans les erreurs,
  ce qui montre la boucle de régénération en action.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.services.generation.prompts import read_data
from app.services.llm.client import Message

_INDEX = re.compile(r"ingredients\.(\d+)\.")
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


def dev_responder(messages: list[Message]) -> str:
    data = read_data(messages) or {}
    demande: dict[str, Any] = data.get("demande", {})
    rejected = _rejected_names(messages)
    portions = int(demande.get("portions") or 1)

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
