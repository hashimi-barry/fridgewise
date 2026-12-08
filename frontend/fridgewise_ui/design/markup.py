"""Petits fragments HTML statiques pour ``st.html`` (compteurs, anneaux).

Sécurité (OWASP, XSS) : ces fragments ne contiennent jamais de texte venant de
l'utilisateur ou du LLM. Ils sont bâtis à partir d'entiers et de libellés écrits
dans le code ; tout est tout de même échappé (``html.escape``) par défense en
profondeur. Les noms d'aliments restent dans du Markdown échappé (``escape_md``).
"""

from __future__ import annotations

from html import escape
from typing import Literal

from fridgewise_ui.design.tokens import expiry_detail, freshness

CountTone = Literal["plain", "warn", "alert", "accent"]


def count_html(value: int, tone: CountTone = "plain", label: str = "") -> str:
    """Nombre qui défile de 0 à ``value`` (CSS seul) ; lu tel quel par les lecteurs d'écran."""
    number = max(0, int(value))
    css = "fw-count" if tone == "plain" else f"fw-count fw-count--{tone}"
    return (
        f'<div class="fw-stat" data-label="{escape(label)}" data-value="{number}">'
        f'<span class="{css}" style="--to: {number}" aria-hidden="true"></span>'
        f'<span class="fw-sr">{number}</span></div>'
    )


def ring_html(status: str | None, days_until_expiry: int | None, estimated: bool) -> str:
    """Anneau de fraîcheur : rempli selon l'urgence, libellé court au centre."""
    ring = freshness(status, days_until_expiry)
    label = escape(f"Péremption : {expiry_detail(days_until_expiry, estimated)}")
    return (
        f'<div class="fw-ring fw-ring--{ring.tone}" style="--to: {int(ring.percent)}" '
        f'role="img" aria-label="{label}"><span>{escape(ring.label)}</span></div>'
    )
