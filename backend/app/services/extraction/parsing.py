"""Transforme la réponse brute du modèle en résultat validé.

Principe : « signaler plutôt que deviner ». Une sortie qui n'est pas du JSON valide est
refusée (ExtractionError). Un champ incertain ou invalide devient `null` avec un
avertissement ; seule l'absence de nom écarte un produit. Les clés inconnues sont
ignorées, ce qui limite ce qu'une consigne cachée dans l'image pourrait injecter.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any

from app.schemas.extraction import ExtractedItem, ExtractionResult
from app.services.categories import Category, normalize_category
from app.services.dates import today
from app.services.units import normalize_quantity

MAX_ITEMS = 50  # limite de POST /inventory/batch
MAX_FUTURE_EXPIRY = timedelta(days=5 * 365)  # même limite que l'inventaire
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class ExtractionError(Exception):
    """La sortie du modèle est inutilisable (traduite en HTTP 422 `extraction_failed`)."""


def _load(raw: str) -> dict[str, Any]:
    text = _FENCE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ExtractionError("la réponse du modèle n'est pas du JSON valide") from exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ExtractionError('la réponse du modèle ne contient pas de liste "items"')
    return data


def _confidence(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return min(1.0, max(0.0, float(value)))


def _expiry(value: Any, label: str, warnings: list[str]) -> date | None:
    if value in (None, ""):
        return None
    try:
        parsed = date.fromisoformat(str(value))
    except ValueError:
        warnings.append(f"Date illisible pour « {label} »")
        return None
    if parsed > today() + MAX_FUTURE_EXPIRY:
        warnings.append(f"Date invraisemblable pour « {label} »")
        return None
    return parsed


def _item(raw: Any, warnings: list[str]) -> ExtractedItem | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not raw["name"].strip():
        warnings.append("Un produit sans nom lisible a été ignoré")
        return None
    name = " ".join(raw["name"].split())[:120]

    category = Category.autre  # catégorie absente : « autre », sans avertissement
    if raw.get("category") not in (None, ""):
        try:
            category = normalize_category(raw["category"])
        except ValueError:
            warnings.append(f"Catégorie à vérifier pour « {name} »")

    quantity = unit = None
    if raw.get("quantity") is not None or raw.get("unit") is not None:
        try:
            q, u = normalize_quantity(raw.get("quantity"), raw.get("unit"))
            quantity, unit = float(q), u
        except ValueError:
            warnings.append(f"Quantité ou unité illisible pour « {name} »")

    return ExtractedItem(
        name=name,
        category=category,
        quantity=quantity,
        unit=unit,
        expiry_date=_expiry(raw.get("expiry_date"), name, warnings),
        expiry_is_estimated=False,  # une date lue sur l'emballage n'est pas une estimation
        confidence=_confidence(raw.get("confidence")),
    )


def parse_extraction(raw: str) -> ExtractionResult:
    data = _load(raw)
    model_warnings = data.get("warnings")
    warnings: list[str] = [w for w in model_warnings if isinstance(w, str)] if isinstance(model_warnings, list) else []

    items: list[ExtractedItem] = []
    for entry in data["items"]:
        item = _item(entry, warnings)
        if item is not None:
            items.append(item)

    if len(items) > MAX_ITEMS:
        warnings.append(f"Seuls les {MAX_ITEMS} premiers produits sont conservés")
        items = items[:MAX_ITEMS]
    if not items:
        warnings.append("Aucun produit reconnu sur cette image")
    return ExtractionResult(items=items, warnings=list(dict.fromkeys(warnings)))
