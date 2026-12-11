"""Affichage sûr de textes non fiables (utilisateur, backend, LLM).

Streamlit interprète le Markdown dans ``st.markdown``, ``st.caption``,
``st.error``, etc. Un nom comme ``![](http://site/pixel)`` chargerait une image
externe (pistage), ``[cliquez](http://...)`` créerait un lien, ``:red[...]`` ou
``$...$`` changerait le rendu. ``escape_md`` neutralise toute cette syntaxe :
le texte s'affiche tel quel. Le HTML, lui, est déjà échappé par Streamlit.

Streamlit transforme aussi en liens les adresses web et les courriels présents
dans le texte (après le Markdown). Un caractère invisible (WORD JOINER, U+2060)
inséré autour de ``@``, ``.`` et ``:`` casse cette détection sans changer l'affichage.
"""

from __future__ import annotations

import re
import unicodedata

_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~:@$&])")
_LINK_BREAKERS = {"@", ".", ":"}
_WORD_JOINER = "\u2060"


def escape_md(text: object) -> str:
    """Échappe chaque caractère de syntaxe Markdown/Streamlit par une barre oblique."""

    def replace(match: re.Match[str]) -> str:
        char = match.group(1)
        if char in _LINK_BREAKERS:
            return _WORD_JOINER + "\\" + char + _WORD_JOINER
        return "\\" + char

    return _SPECIAL.sub(replace, str(text)).replace("\n", " ")


# Séparateur visuel entre deux informations : un espace cadratin (U+2003), que le
# navigateur ne réduit pas, à la place des points médians et des tirets.
GAP = "\u2003"


def spaced(parts) -> str:
    """« Légumes  demain  estimée » : informations séparées par un simple blanc."""
    return GAP.join(str(p) for p in parts if p)


def strip_accents(text: str) -> str:
    """« Épinards » → « Epinards » (recherche insensible aux accents)."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
