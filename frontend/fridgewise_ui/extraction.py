"""Logique de l'ajout par photo, indépendante de Streamlit (testable).

Principe du projet : l'IA propose, l'utilisateur confirme. Rien n'est
enregistré sans validation explicite de l'écran de confirmation, et chaque
ligne corrigée est revalidée avant l'envoi à ``POST /inventory/batch``.
"""

from __future__ import annotations

import io
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from PIL import Image, ImageOps
from pydantic import ValidationError

from fridgewise_ui.contracts import ExtractionResult, InventoryItemCreate
from fridgewise_ui.contracts.common import CATEGORIES
from fridgewise_ui.contracts.extraction import CONFIDENCE_REVIEW_THRESHOLD, ExtractedItem
from fridgewise_ui.text import GAP, spaced, strip_accents

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # limite de /ai/extract : ce que le serveur accepte
# Limite du téléversement (config.toml) : au-delà, la photo est refusée.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
RESIZE_SIDES = (2000, 1600, 1200)  # côté le plus long, essayés dans l'ordre
MAX_BATCH = 50  # limite de /inventory/batch
ALLOWED_UNITS = ("g", "kg", "ml", "l", "unit")

# Signatures binaires (« magic bytes ») : le type déclaré par le navigateur ne suffit pas.
_SIGNATURES: tuple[tuple[str, bytes, int], ...] = (
    ("image/jpeg", b"\xff\xd8\xff", 0),
    ("image/png", b"\x89PNG\r\n\x1a\n", 0),
    ("image/webp", b"WEBP", 8),
)

FORMAT_ERROR = "Format non reconnu : utilisez une photo JPEG, PNG ou WebP."

COLUMNS = (
    "a_verifier",
    "name",
    "quantity",
    "unit",
    "category",
    "expiry_date",
    "estimated",
    "remove",
)


@dataclass(frozen=True, slots=True)
class ImageCheck:
    mime: str | None
    error: str | None = None


try:  # photos HEIC/HEIF des iPhone : lues si pillow-heif est installé
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:  # pragma: no cover - dépend de l'installation
    HEIC_SUPPORTED = False

_HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heif")


def _is_heic(data: bytes) -> bool:
    return data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS


def _detect_mime(data: bytes) -> str | None:
    """Type réel de l'image d'après ses premiers octets."""
    for mime, signature, offset in _SIGNATURES:
        if data[offset : offset + len(signature)] == signature:
            if mime == "image/webp" and data[:4] != b"RIFF":
                continue
            return mime
    return None


def check_image(data: bytes) -> ImageCheck:
    """Vérifie taille (5 Mo, limite du serveur) et contenu réel de l'image avant tout envoi."""
    if not data:
        return ImageCheck(None, "L'image est vide.")
    if len(data) > MAX_IMAGE_BYTES:
        return ImageCheck(None, "Image trop lourde : 5 Mo au maximum.")
    mime = _detect_mime(data)
    if mime is None:
        return ImageCheck(None, FORMAT_ERROR)
    return ImageCheck(mime)


@dataclass(frozen=True, slots=True)
class PreparedImage:
    data: bytes
    mime: str | None
    error: str | None = None
    resized: bool = False


def prepare_image(data: bytes) -> PreparedImage:
    """Image prête à envoyer : une photo de plus de 5 Mo est réduite ici, pas refusée.

    Une photo HEIC (iPhone) est convertie en JPEG.

    Les photos de téléphone dépassent souvent 5 Mo. On les redessine en JPEG, côté le plus
    long à 2000 px puis moins si besoin (assez pour lire un reçu), orientation EXIF respectée.
    Au-delà de 25 Mo, ou si le fichier n'est pas une vraie image, on refuse.
    """
    if not data:
        return PreparedImage(b"", None, "L'image est vide.")
    if len(data) > MAX_UPLOAD_BYTES:
        return PreparedImage(b"", None, "Image trop lourde : 25 Mo au maximum.")
    heic = _is_heic(data)
    mime = _detect_mime(data)
    if mime is None and not heic:
        return PreparedImage(b"", None, FORMAT_ERROR)
    if heic and not HEIC_SUPPORTED:
        return PreparedImage(
            b"", None, "Les photos HEIC ne sont pas prises en charge ici : exportez-la en JPEG."
        )
    # Le serveur n'accepte pas HEIC : on convertit toujours en JPEG.
    if not heic and len(data) <= MAX_IMAGE_BYTES:
        return PreparedImage(data, mime)
    try:
        with Image.open(io.BytesIO(data)) as source:
            picture = ImageOps.exif_transpose(source).convert("RGB")
        for side in RESIZE_SIDES:
            work = picture.copy()
            work.thumbnail((side, side))
            for quality in (85, 70):
                buffer = io.BytesIO()
                work.save(buffer, "JPEG", quality=quality, optimize=True)
                if buffer.tell() <= MAX_IMAGE_BYTES * 0.9:  # marge sous la limite du serveur
                    return PreparedImage(buffer.getvalue(), "image/jpeg", resized=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        return PreparedImage(
            b"", None, "Cette image n'a pas pu être lue : essayez une autre photo."
        )
    return PreparedImage(
        b"", None, "Impossible de réduire cette image assez : essayez une photo plus légère."
    )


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
                "remove": False,
            }
        )
    return sorted(rows, key=lambda row: row["a_verifier"] == "✓")


def keep_user_dates(
    original: list[dict[str, Any]],
    edited: list[dict[str, Any]],
    ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Une date proposée que l'utilisateur a modifiée devient une date saisie (non estimée).

    ``ids`` donne, pour chaque ligne éditée, l'indice de la ligne d'origine (l'index que
    ``st.data_editor`` conserve) : sans lui, supprimer une ligne décalerait toutes les
    suivantes et leurs dates estimées seraient prises à tort pour des dates saisies.
    Sans ``ids``, on suppose que ``edited`` suit l'ordre de ``original``.
    """
    result = []
    for number, row in enumerate(edited):
        row = dict(row)
        position = ids[number] if ids is not None else number
        before = original[position] if 0 <= position < len(original) else None
        if (
            before
            and before.get("prefilled")
            and _as_date(row.get("expiry_date")) != _as_date(before["expiry_date"])
        ):
            row["estimated"] = False
        result.append(row)
    return result


def count_to_review(rows: Iterable[dict[str, Any]]) -> int:
    """Lignes encore à vérifier : une ligne retirée, ou dont la quantité manquante vient d'être
    remplie, ne compte plus. Une lecture « incertaine » reste signalée."""
    count = 0
    for row in rows:
        note = str(row.get("a_verifier", ""))
        if row.get("remove") or not note.startswith("⚠"):
            continue
        quantity_missing = _blank(row.get("quantity")) or _blank(row.get("unit"))
        if "incertain" in note or ("quantité" in note and quantity_missing):
            count += 1
    return count


def count_to_save(rows: Iterable[dict[str, Any]]) -> int:
    """Lignes qui seront envoyées : ni cochées « retirer », ni entièrement vides."""
    fields = ("name", "quantity", "unit", "category", "expiry_date")
    return sum(
        1
        for row in rows
        if not row.get("remove") and not all(_blank(row.get(field)) for field in fields)
    )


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
        if row.get("remove") or all(_blank(row.get(field)) for field in fields):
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


# --- Doublons d'un même reçu ----------------------------------------------------------

# unité -> (unité de base, facteur) : 1 kg = 1000 g, 1 l = 1000 ml
_UNIT_FACTORS: dict[str, tuple[str, float]] = {
    "g": ("g", 1.0), "kg": ("g", 1000.0), "ml": ("ml", 1.0), "l": ("ml", 1000.0),
    "unit": ("unit", 1.0),
}  # fmt: skip


def name_key(name: Any) -> str:
    """Nom comparable : sans accents, sans casse ni ponctuation, pluriel simple ignoré.

    « Bananes », « banane » et « BANANE » donnent la même clé.
    """
    words = re.findall(r"[a-z0-9]+", strip_accents(str(name or "")).lower())
    return " ".join(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words)


def _family(row: Mapping[str, Any]) -> str | None:
    entry = _UNIT_FACTORS.get(str(row.get("unit") or ""))
    return entry[0] if entry else None


def _number(value: Any) -> float | None:
    if _blank(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def find_duplicates(rows: list[dict[str, Any]]) -> list[list[int]]:
    """Groupes d'indices de lignes qui désignent le même produit (même nom, même famille d'unité).

    Des unités incompatibles (grammes et unités) ne se fusionnent pas : la quantité n'aurait
    aucun sens. Les lignes cochées « retirer » sont ignorées.
    """
    groups: dict[tuple[str, str | None], list[int]] = {}
    for index, row in enumerate(rows):
        if row.get("remove") or _blank(row.get("name")):
            continue
        key = name_key(row["name"])
        if key:
            groups.setdefault((key, _family(row)), []).append(index)
    return [indices for indices in groups.values() if len(indices) > 1]


def _reasons(note: Any) -> list[str]:
    text = str(note or "")
    if not text.startswith("⚠"):
        return []
    return [part for part in text.removeprefix("⚠").strip().split(GAP) if part]


def _merge_group(group: list[dict[str, Any]]) -> dict[str, Any]:
    family = _family(group[0])
    total: float | None = None
    for row in group:
        quantity = _number(row.get("quantity"))
        if quantity is not None:
            factor = _UNIT_FACTORS.get(str(row.get("unit") or ""), ("", 1.0))[1]
            total = (total or 0.0) + quantity * factor
    quantity_out = None if total is None else round(total, 3)

    dated = [(d, row) for row in group if (d := _as_date(row.get("expiry_date"))) is not None]
    # la date la plus proche est la plus prudente
    earliest = min(dated, key=lambda pair: pair[0]) if dated else None

    reasons: list[str] = []
    for row in group:
        for reason in _reasons(row.get("a_verifier")):
            if reason not in reasons:
                reasons.append(reason)
    if quantity_out is not None and family is not None and "quantité" in reasons:
        reasons.remove("quantité")

    category = next(
        (r.get("category") for r in group if r.get("category") not in (None, "", "autre")), "autre"
    )
    merged = dict(group[0])
    merged.update(
        quantity=quantity_out,
        unit=family if family else group[0].get("unit"),
        category=category,
        expiry_date=earliest[0] if earliest else None,
        estimated=bool(earliest[1].get("estimated")) if earliest else False,
        prefilled=False,
        remove=False,
        a_verifier="⚠ " + spaced(reasons) if reasons else "✓",
    )
    return merged


def merge_rows(
    rows: list[dict[str, Any]], groups: list[list[int]] | None = None
) -> tuple[list[dict[str, Any]], int]:
    """Fusionne les doublons : quantités additionnées (kg/g et l/ml convertis), date la plus proche.

    Renvoie les nouvelles lignes et le nombre de lignes qui ont disparu. La première ligne
    de chaque groupe garde sa place et son nom.
    """
    groups = find_duplicates(rows) if groups is None else groups
    dropped: set[int] = set()
    merged_at: dict[int, dict[str, Any]] = {}
    for indices in groups:
        merged_at[indices[0]] = _merge_group([rows[i] for i in indices])
        dropped.update(indices[1:])
    out = [merged_at.get(i, row) for i, row in enumerate(rows) if i not in dropped]
    return out, len(dropped)


def describe_duplicates(rows: list[dict[str, Any]], groups: list[list[int]]) -> list[str]:
    """Phrases de l'aperçu : « Bananes : 3 lignes (n° 1, 3, 4) → 1260 g »."""
    lines = []
    for indices in groups:
        merged = _merge_group([rows[i] for i in indices])
        quantity = merged.get("quantity")
        if quantity is None:
            total = "quantité à compléter"
        else:
            total = f"{quantity:g} {merged.get('unit') or ''}".strip()
        numbers = ", ".join(str(i + 1) for i in indices)
        lines.append(f"{rows[indices[0]]['name']} : {len(indices)} lignes (n° {numbers}) → {total}")
    return lines
