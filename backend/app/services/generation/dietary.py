"""Préférences alimentaires -> termes interdits, vérifiés de façon déterministe.

FILET DE SÉCURITÉ, PAS UNE GARANTIE. Les préférences sont d'abord envoyées au LLM
dans le prompt ; ce contrôle attrape ses oublis les plus évidents. Limites connues :
- liste de mots-clés de base, forcément incomplète (ex. « mortadelle » non listée) ;
- pas de synonymes ni de produits transformés (bouillon, sauce Worcestershire…) ;
- quelques exceptions évitent les faux positifs courants (« lait de coco » pour
  « sans lactose », « pâte de tomate » pour « sans gluten »), mais pas tous ;
- une préférence inconnue de cette table n'est contrôlée que par le prompt
  (voir unsupported_preferences).

La comparaison réutilise find_excluded_ingredients (app/services/recipes.py,
membre 2) : minuscules, accents et pluriel simple ignorés, tous les mots du terme
doivent apparaître dans le nom. Termes écrits avec « oe » (voir fold_ligatures).
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from app.services.recipes import find_excluded_ingredients


def fold_ligatures(text: str) -> str:
    """« œ » -> « oe », « æ » -> « ae ».

    Contournement : la normalisation de find_excluded_ingredients supprime ces
    lettres (« bœuf » y devient {"b", "uf"}) ; signalé au membre 2.
    """
    return text.replace("œ", "oe").replace("Œ", "Oe").replace("æ", "ae").replace("Æ", "Ae")


def matches_any(name: str, terms: Iterable[str]) -> str | None:
    """Premier terme (d'origine) contenu dans `name`, ou None."""
    for term in terms:
        if find_excluded_ingredients([fold_ligatures(name)], [fold_ligatures(term)]):
            return term
    return None


@dataclass(frozen=True)
class TermGroup:
    terms: tuple[str, ...]
    # Si le nom contient l'un de ces termes, le groupe ne s'applique pas
    exceptions: tuple[str, ...] = ()


_MEAT = TermGroup((
    "viande", "boeuf", "veau", "porc", "jambon", "bacon", "lardon", "saucisse", "saucisson",
    "chorizo", "salami", "pepperoni", "prosciutto", "poulet", "dinde", "canard", "agneau",
    "mouton", "lapin", "steak", "gelatine",
))
_SEAFOOD = TermGroup((
    "poisson", "saumon", "thon", "morue", "truite", "sardine", "anchois", "tilapia", "aiglefin",
    "crevette", "homard", "crabe", "moule", "petoncle", "calmar", "fruits de mer",
))
_DAIRY = TermGroup(
    ("lait", "fromage", "creme", "beurre", "yogourt", "yaourt"),
    exceptions=("coco", "amande", "avoine", "soja", "riz", "cajou", "arachide", "vegetal", "sans lactose"),
)
_OTHER_ANIMAL = TermGroup(("oeuf", "miel", "mayonnaise"))
_GLUTEN = TermGroup(
    ("ble", "farine", "pain", "pate", "orge", "seigle", "couscous", "semoule", "chapelure", "biere", "baguette"),
    exceptions=("riz", "mais", "sarrasin", "quinoa", "pois chiche", "sans gluten", "tomate", "curry", "arachide"),
)
_PORK = TermGroup(("porc", "jambon", "bacon", "lardon", "chorizo", "saucisson", "prosciutto", "pepperoni"))

# Clé = préférence normalisée (minuscules, sans accents)
_RULES: dict[str, tuple[TermGroup, ...]] = {
    "vegetarien": (_MEAT, _SEAFOOD),
    "vegetarienne": (_MEAT, _SEAFOOD),
    "pescetarien": (_MEAT,),
    "pescetarienne": (_MEAT,),
    "vegetalien": (_MEAT, _SEAFOOD, _DAIRY, _OTHER_ANIMAL),
    "vegetalienne": (_MEAT, _SEAFOOD, _DAIRY, _OTHER_ANIMAL),
    "vegan": (_MEAT, _SEAFOOD, _DAIRY, _OTHER_ANIMAL),
    "vegane": (_MEAT, _SEAFOOD, _DAIRY, _OTHER_ANIMAL),
    "sans gluten": (_GLUTEN,),
    "sans lactose": (_DAIRY,),
    "sans produits laitiers": (_DAIRY,),
    "sans porc": (_PORK,),
}


def _key(preference: str) -> str:
    plain = unicodedata.normalize("NFKD", preference.strip().lower())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split())


def unsupported_preferences(preferences: Iterable[str]) -> list[str]:
    """Préférences sans contrôle déterministe (seul le prompt les fait respecter)."""
    return [p for p in preferences if p.strip() and _key(p) not in _RULES]


def find_dietary_conflict(name: str, preferences: Iterable[str]) -> tuple[str, str] | None:
    """(préférence, terme) si `name` contredit une préférence, sinon None."""
    for preference in preferences:
        for group in _RULES.get(_key(preference), ()):
            term = matches_any(name, group.terms)
            if term and not matches_any(name, group.exceptions):
                return preference, term
    return None
