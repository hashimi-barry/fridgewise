"""Mesure de la qualité de l'extraction par photo (évaluation des modèles de vision).

Ce module est pur : il compare des produits attendus (annotés à la main) à ceux qu'un
modèle a extraits, et calcule les indicateurs du projet. Il n'appelle aucun modèle et ne
lit aucune image ; le script backend/eval/run_eval.py s'en sert.

Définitions (voir data/eval/README.md) :
- un produit extrait est « apparié » à un produit attendu si leurs noms se ressemblent ;
- la justesse d'un champ (nom, quantité, unité, date) se calcule sur les produits ATTENDUS :
  un produit manqué compte comme une erreur sur ses quatre champs ;
- un champ illisible doit rester null : deviner une valeur est une erreur (« signaler plutôt
  que deviner ») ;
- un produit extrait sans équivalent attendu est « inventé » (hallucination).
"""

from __future__ import annotations

import json
import re
import statistics
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from app.schemas.extraction import ExtractedItem, ExtractionResult
from app.services.units import normalize_quantity

FIELDS = ("name", "quantity", "unit", "date")
NAME_SIMILARITY = 0.8
QUANTITY_TOLERANCE = 0.05  # 5 % d'écart relatif accepté
TARGET_ACCURACY = 0.85  # objectif de l'équipe, par champ


@dataclass(frozen=True)
class ExpectedItem:
    name: str
    quantity: float | None = None  # unité canonique (g, ml, unit) ; null si absente de la photo
    unit: str | None = None
    expiry_date: date | None = None  # seulement si imprimée sur la photo


@dataclass(frozen=True)
class PhotoCase:
    photo: str
    kind: str  # recu, emballage, frigo, ...
    items: tuple[ExpectedItem, ...]
    note: str = ""


@dataclass
class PhotoScore:
    photo: str
    kind: str
    expected: int
    predicted: int
    matched: int
    correct: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))
    invented: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class RunRecord:
    """Ce qui s'est passé pour une photo : réponse analysée, ou raison de l'échec."""

    photo: str
    kind: str
    status: str  # ok | invalid_json | unavailable
    latency_s: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    detail: str = ""


# --- Annotations ------------------------------------------------------------------------------


def load_cases(path: Path) -> list[PhotoCase]:
    """Lit data/eval/annotations.json. Les quantités sont converties en unités canoniques."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = []
    for entry in raw["photos"]:
        items = []
        for it in entry.get("items", []):
            quantity, unit = it.get("quantity"), it.get("unit")
            if quantity is not None:
                q, u = normalize_quantity(quantity, unit)
                quantity, unit = float(q), u.value
            elif unit is not None:
                raise ValueError(f"{entry['photo']} : unité sans quantité pour « {it['name']} »")
            expiry = date.fromisoformat(it["expiry_date"]) if it.get("expiry_date") else None
            items.append(ExpectedItem(it["name"], quantity, unit, expiry))
        cases.append(PhotoCase(entry["photo"], entry.get("kind", "autre"), tuple(items), entry.get("note", "")))
    return cases


def expected_as_model_json(case: PhotoCase) -> str:
    """Réponse JSON parfaite pour une photo (sert au fournisseur « oracle » : test du banc d'essai)."""
    return json.dumps(
        {
            "items": [
                {
                    "name": i.name,
                    "category": "autre",
                    "quantity": i.quantity,
                    "unit": i.unit,
                    "expiry_date": i.expiry_date.isoformat() if i.expiry_date else None,
                    "confidence": 1.0,
                }
                for i in case.items
            ],
            "warnings": [],
        },
        ensure_ascii=False,
    )


# --- Appariement ------------------------------------------------------------------------------


def normalize_name(text: str) -> str:
    """Minuscules, sans accents ni ponctuation : « Lait 2 % » et « lait 2% » se valent."""
    ligatures = text.replace("œ", "oe").replace("Œ", "oe").replace("æ", "ae").replace("Æ", "ae")
    decomposed = unicodedata.normalize("NFKD", ligatures)
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", base.lower()).strip()


def name_similarity(a: str, b: str) -> float:
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ratio = SequenceMatcher(None, na, nb).ratio()
    if min(len(na), len(nb)) >= 4 and (na in nb or nb in na):
        ratio = max(ratio, 0.85)  # « yogourt » dans « yogourt grec nature »
    return ratio


def match_items(expected: tuple[ExpectedItem, ...], predicted: list[ExtractedItem]) -> list[tuple[int, int]]:
    """Paires (index attendu, index extrait), gloutonnes par similarité décroissante."""
    scored = sorted(
        (
            (name_similarity(e.name, p.name), i, j)
            for i, e in enumerate(expected)
            for j, p in enumerate(predicted)
        ),
        key=lambda t: (-t[0], t[1], t[2]),  # égalité : l'ordre de la photo décide, résultat stable
    )
    used_e: set[int] = set()
    used_p: set[int] = set()
    pairs = []
    for score, i, j in scored:
        if score < NAME_SIMILARITY:
            break
        if i in used_e or j in used_p:
            continue
        used_e.add(i)
        used_p.add(j)
        pairs.append((i, j))
    return pairs


# --- Justesse des champs ----------------------------------------------------------------------


def quantity_ok(expected: float | None, predicted: float | None) -> bool:
    if expected is None:
        return predicted is None  # illisible : le modèle doit signaler, pas deviner
    if predicted is None:
        return False
    return abs(predicted - expected) <= QUANTITY_TOLERANCE * abs(expected)


def unit_ok(expected: str | None, predicted: Any) -> bool:
    return expected == (str(predicted.value) if hasattr(predicted, "value") else predicted)


def date_ok(expected: date | None, predicted: date | None) -> bool:
    return expected == predicted  # une date inventée est une erreur, comme une date manquée


def score_photo(case: PhotoCase, result: ExtractionResult) -> PhotoScore:
    predicted = result.items
    pairs = match_items(case.items, predicted)
    score = PhotoScore(case.photo, case.kind, len(case.items), len(predicted), len(pairs))
    matched_e = {i for i, _ in pairs}
    matched_p = {j for _, j in pairs}
    for i, j in pairs:
        e, p = case.items[i], predicted[j]
        score.correct["name"] += 1
        checks = {
            "quantity": quantity_ok(e.quantity, p.quantity),
            "unit": unit_ok(e.unit, p.unit),
            "date": date_ok(e.expiry_date, p.expiry_date),
        }
        for name, ok in checks.items():
            if ok:
                score.correct[name] += 1
            else:
                want, got = _expected_value(e, name), _predicted_value(p, name)
                score.errors.append(f"{e.name} : {name} (attendu {want}, extrait {got})")
    score.missed = [e.name for i, e in enumerate(case.items) if i not in matched_e]
    score.invented = [p.name for j, p in enumerate(predicted) if j not in matched_p]
    return score


def failed_score(case: PhotoCase) -> PhotoScore:
    """Photo sans réponse exploitable (JSON invalide, service en panne) : tous les produits sont manqués."""
    return PhotoScore(case.photo, case.kind, len(case.items), 0, 0, missed=[i.name for i in case.items])


def _expected_value(e: ExpectedItem, name: str) -> Any:
    return {"quantity": e.quantity, "unit": e.unit, "date": e.expiry_date}[name]


def _predicted_value(p: ExtractedItem, name: str) -> Any:
    return {"quantity": p.quantity, "unit": p.unit.value if p.unit else None, "date": p.expiry_date}[name]


# --- Agrégation -------------------------------------------------------------------------------


def estimate_cost(input_tokens: int, output_tokens: int, price_in: float, price_out: float) -> float:
    """Coût en dollars ; les prix sont en dollars par million de jetons."""
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def summarize(
    scores: list[PhotoScore],
    runs: list[RunRecord],
    price_in: float = 0.0,
    price_out: float = 0.0,
) -> dict[str, Any]:
    """Indicateurs globaux et par type de photo. Les photos en échec comptent comme des erreurs."""
    def block(subset: list[PhotoScore]) -> dict[str, Any]:
        expected = sum(s.expected for s in subset)
        predicted = sum(s.predicted for s in subset)
        matched = sum(s.matched for s in subset)
        out: dict[str, Any] = {"photos": len(subset), "expected_items": expected, "predicted_items": predicted}
        for name in FIELDS:
            out[f"{name}_accuracy"] = _ratio(sum(s.correct[name] for s in subset), expected)
        out["invented_items"] = sum(len(s.invented) for s in subset)
        out["missed_items"] = sum(len(s.missed) for s in subset)
        out["precision"] = _ratio(matched, predicted)
        return out

    kinds: dict[str, list[PhotoScore]] = defaultdict(list)
    for s in scores:
        kinds[s.kind].append(s)

    total_runs = len(runs)
    invalid = sum(1 for r in runs if r.status == "invalid_json")
    unavailable = sum(1 for r in runs if r.status == "unavailable")
    latencies = [r.latency_s for r in runs if r.status == "ok"]
    in_tok = sum(r.input_tokens or 0 for r in runs)
    out_tok = sum(r.output_tokens or 0 for r in runs)
    has_usage = any(r.input_tokens is not None for r in runs)
    cost = estimate_cost(in_tok, out_tok, price_in, price_out) if has_usage and (price_in or price_out) else None

    summary = {
        "overall": block(scores),
        "by_kind": {k: block(v) for k, v in sorted(kinds.items())},
        "runs": total_runs,
        "invalid_json_rate": _ratio(invalid, total_runs),
        "unavailable": unavailable,
        "latency_mean_s": statistics.fmean(latencies) if latencies else None,
        "latency_p95_s": _percentile(latencies, 0.95),
        "input_tokens": in_tok if has_usage else None,
        "output_tokens": out_tok if has_usage else None,
        "cost_usd": cost,
    }
    return summary


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


def meets_target(summary: dict[str, Any]) -> dict[str, bool]:
    """Chaque champ atteint-il l'objectif de 85 % ?"""
    overall = summary["overall"]
    return {name: (overall[f"{name}_accuracy"] or 0.0) >= TARGET_ACCURACY for name in FIELDS}
