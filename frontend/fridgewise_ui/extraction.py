"""Logique de l'ajout par photo, indépendante de Streamlit (testable).

Principe du projet : l'IA propose, l'utilisateur confirme. Rien n'est
enregistré sans validation explicite de l'écran de confirmation, et chaque
ligne corrigée est revalidée avant l'envoi à ``POST /inventory/batch``.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import ValidationError

from fridgewise_ui.contracts import ExtractionResult, InventoryItemCreate
from fridgewise_ui.contracts.common import CATEGORIES
from fridgewise_ui.contracts.extraction import CONFIDENCE_REVIEW_THRESHOLD, ExtractedItem
from fridgewise_ui.text import spaced

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # limite annoncée pour /ai/extract
MAX_BATCH = 50  # limite de /inventory/batch
ALLOWED_UNITS = ("g", "kg", "ml", "l", "unit")

# Signatures binaires (« magic bytes ») : le type déclaré par le navigateur ne suffit pas.
_SIGNATURES: tuple[tuple[str, bytes, int], ...] = (
    ("image/jpeg", b"\xff\xd8\xff", 0),
    ("image/png", b"\x89PNG\r\n\x1a\n", 0),
    ("image/webp", b"WEBP", 8),
)

COLUMNS = ("a_verifier", "name", "quantity", "unit", "category", "expiry_date", "estimated")


@dataclass(frozen=True, slots=True)
class ImageCheck:
    mime: str | None
    error: str | None = None


def check_image(data: bytes) -> ImageCheck:
    """Vérifie taille et contenu réel de l'image avant tout envoi."""
    if not data:
        return ImageCheck(None, "L'image est vide.")
    if len(data) > MAX_IMAGE_BYTES:
        return ImageCheck(None, "Image trop lourde : 5 Mo au maximum.")
    for mime, signature, offset in _SIGNATURES:
        if data[offset : offset + len(signature)] == signature:
            if mime == "image/webp" and data[:4] != b"RIFF":
                continue
            return ImageCheck(mime)
    return ImageCheck(None, "Format non reconnu : utilisez une photo JPEG, PNG ou WebP.")


def review_note(item: ExtractedItem) -> str:
    """Raison affichée dans la colonne « À vérifier » (vide si rien à signaler)."""
    reasons = []
    if item.quantity is None or item.unit is None:
        reasons.append("quantité")
    if item.confidence is not None and item.confidence < CONFIDENCE_REVIEW_THRESHOLD:
        reasons.append("incertain")
    return "⚠ " + spaced(reasons) if reasons else "✓"


def proposed_date(
    category: str | None, shelf_life: Mapping[str, int | None], today: date
) -> date | None:
    """Date proposée (PR #20) : aujourd'hui + durée de la catégorie ; None si trop variable."""
    days = shelf_life.get(category or "")
    return None if days is None else today + timedelta(days=days)


def to_rows(
    result: ExtractionResult,
    shelf_life: Mapping[str, int | None] | None = None,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Lignes du tableau de confirmation, les produits à vérifier en premier.

    Un produit sans date imprimée reçoit une date proposée selon sa catégorie,
    marquée estimée (``prefilled``) : l'utilisateur la garde, la corrige ou l'efface.
    """
    rows = []
    for item in result.items:
        expiry, estimated, prefilled = item.expiry_date, item.expiry_is_estimated, False
        if expiry is None and shelf_life and today:
            expiry = proposed_date(item.category, shelf_life, today)
            estimated = prefilled = expiry is not None
        rows.append(
            {
                "a_verifier": review_note(item),
                "name": item.name,
                "quantity": item.quantity,
                "unit": item.unit if item.unit in ALLOWED_UNITS else None,
                "category": item.category,
                "expiry_date": expiry,
                "estimated": estimated,
                "prefilled": prefilled,
            }
        )
    return sorted(rows, key=lambda row: row["a_verifier"] == "✓")


def keep_user_dates(
    original: list[dict[str, Any]], edited: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Une date proposée que l'utilisateur a modifiée devient une date saisie (non estimée).

    ``edited`` garde l'ordre de ``original`` pour les lignes existantes ; les lignes
    ajoutées dans le tableau suivent et restent telles quelles.
    """
    result = []
    for number, row in enumerate(edited):
        row = dict(row)
        before = original[number] if number < len(original) else None
        if (
            before
            and before.get("prefilled")
            and _as_date(row.get("expiry_date")) != _as_date(before["expiry_date"])
        ):
            row["estimated"] = False
        result.append(row)
    return result


def count_to_review(rows: Iterable[dict[str, Any]]) -> int:
    return sum(1 for row in rows if str(row.get("a_verifier", "")).startswith("⚠"))


def _blank(value: Any) -> bool:
    """Cellule vide : None, chaîne vide, NaN/NaT de pandas."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value) in {"NaT", "nan", "None"}


def _as_date(value: Any) -> date | None:
    if _blank(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "date"):  # pandas.Timestamp
        return value.date()
    return date.fromisoformat(str(value)[:10])


def rows_to_creates(
    rows: Iterable[dict[str, Any]],
) -> tuple[list[InventoryItemCreate], list[str]]:
    """Convertit les lignes corrigées en corps de ``/inventory/batch``.

    Une ligne entièrement vide est ignorée (ajoutée puis abandonnée). Toute
    autre ligne incomplète produit un message « Ligne N : … » et rien n'est
    envoyé tant qu'il reste une erreur.
    """
    creates: list[InventoryItemCreate] = []
    errors: list[str] = []
    for number, row in enumerate(rows, start=1):
        fields = ("name", "quantity", "unit", "category", "expiry_date")
        if all(_blank(row.get(field)) for field in fields):
            continue
        problems = []
        if _blank(row.get("name")):
            problems.append("le nom est obligatoire")
        if _blank(row.get("quantity")) or float(row.get("quantity") or 0) <= 0:
            problems.append("indiquez une quantité supérieure à 0")
        if row.get("unit") not in ALLOWED_UNITS:
            problems.append("choisissez une unité")
        category = row.get("category") if row.get("category") in CATEGORIES else "autre"
        if problems:
            errors.append(f"Ligne {number} : " + ", ".join(problems) + ".")
            continue
        try:
            creates.append(
                InventoryItemCreate(
                    name=str(row["name"]).strip(),
                    category=category,
                    quantity=float(row["quantity"]),
                    unit=row["unit"],
                    expiry_date=_as_date(row.get("expiry_date")),
                    expiry_is_estimated=bool(row.get("estimated"))
                    and not _blank(row.get("expiry_date")),
                    source="photo",
                )
            )
        except (ValidationError, ValueError):
            errors.append(f"Ligne {number} : données invalides (nom trop long ou date incorrecte).")
    if not errors and not creates:
        errors.append("Aucun produit à enregistrer.")
    if len(creates) > MAX_BATCH:
        errors.append(f"{MAX_BATCH} produits au maximum par envoi.")
    return creates, errors
