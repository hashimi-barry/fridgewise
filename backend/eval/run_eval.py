"""Banc d'essai des modèles de vision (membre 3).

Même consigne (prompts.py) et mêmes photos pour chaque fournisseur, puis comparaison :

    cd backend
    python eval/run_eval.py run --provider oracle --label test-banc
    python eval/run_eval.py run --provider providers:anthropic_haiku --label haiku   # voir providers.py
    python eval/run_eval.py compare ../data/eval/results/modele-a.json ../data/eval/results/modele-b.json

Fournisseurs :
- oracle : renvoie la réponse parfaite (vérifie que le banc d'essai donne 100 %) ;
- demo : le reçu fictif de FakeVisionClient (aucun intérêt pour mesurer, sert à voir la sortie) ;
- module:fabrique : n'importe quel objet qui respecte VisionClient (voir vision.py). Le client
  peut exposer `last_usage = (jetons_entrée, jetons_sortie)` après chaque appel pour le coût.

Les photos restent sur l'ordinateur (data/eval/photos/ est ignoré par git).
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # pour --provider providers:<fabrique>
# L'évaluation n'utilise ni base ni jetons, mais la configuration de l'appli exige ces deux valeurs.
os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")
os.environ.setdefault("JWT_SECRET", "evaluation-sans-base-0123456789-abcdefghijklmnop")

from app.routers.ai import MAX_IMAGE_BYTES, detect_media_type
from app.services.extraction.evaluation import (
    FIELDS,
    TARGET_ACCURACY,
    PhotoCase,
    RunRecord,
    expected_as_model_json,
    failed_score,
    load_cases,
    meets_target,
    score_photo,
    summarize,
)
from app.services.extraction.parsing import ExtractionError, parse_extraction
from app.services.extraction.prompts import SYSTEM_PROMPT, build_instruction
from app.services.extraction.vision import FakeVisionClient, VisionClient
from app.services.llm.client import LLMUnavailableError

EVAL_DIR = BACKEND.parent / "data" / "eval"
REFERENCE_DATE = date(2026, 12, 3)  # date du jour des annotations : les dates sans année en dépendent
LABELS = {"name": "Nom", "quantity": "Quantité", "unit": "Unité", "date": "Date"}


class OracleClient:
    """Répond exactement ce qui est annoté : sert à tester le banc d'essai lui-même."""

    provider = "oracle"

    def __init__(self, cases: list[PhotoCase]) -> None:
        self._by_photo = {c.photo: c for c in cases}
        self.current: str | None = None

    def extract(self, image: bytes, media_type: str, system: str, instruction: str) -> str:
        return expected_as_model_json(self._by_photo[self.current])


def load_provider(spec: str, cases: list[PhotoCase]) -> VisionClient:
    if spec == "oracle":
        return OracleClient(cases)  # type: ignore[return-value]
    if spec == "demo":
        return FakeVisionClient()
    module_name, _, factory = spec.partition(":")
    if not factory:
        raise SystemExit("Fournisseur : oracle, demo ou module:fabrique")
    return getattr(importlib.import_module(module_name), factory)()


def run_case(client: VisionClient, case: PhotoCase, photos: Path, allow_missing: bool) -> tuple[RunRecord, object]:
    path = photos / case.photo
    if path.exists():
        data = path.read_bytes()
        media_type = detect_media_type(data)
        if media_type is None:
            raise SystemExit(f"{case.photo} : format non pris en charge (JPEG, PNG ou WebP)")
        if len(data) > MAX_IMAGE_BYTES:
            print(f"  ! {case.photo} dépasse 5 Mo : l'API la refuserait (à redimensionner)")
    elif allow_missing:
        data, media_type = b"", "image/jpeg"
    else:
        raise SystemExit(f"Photo absente : {path} (ou utilisez --allow-missing-photos avec oracle)")

    if hasattr(client, "current"):
        client.current = case.photo
    start = time.perf_counter()
    try:
        raw = client.extract(data, media_type, SYSTEM_PROMPT, build_instruction(REFERENCE_DATE))
        latency = time.perf_counter() - start
    except LLMUnavailableError as exc:
        return RunRecord(case.photo, case.kind, "unavailable", time.perf_counter() - start, detail=str(exc)), None
    usage = getattr(client, "last_usage", None) or (None, None)
    try:
        result = parse_extraction(raw)
    except ExtractionError as exc:
        stop = getattr(client, "last_stop", None)
        extrait = raw.strip().replace("\n", " ")
        extrait = extrait if len(extrait) <= 400 else f"{extrait[:200]} […] {extrait[-200:]}"
        detail = f"{exc} | arrêt={stop} | {len(raw)} caractères | {extrait}"
        return RunRecord(case.photo, case.kind, "invalid_json", latency, *usage, detail=detail), None
    return RunRecord(case.photo, case.kind, "ok", latency, *usage), result


def pct(value: float | None) -> str:
    return "—" if value is None else f"{100 * value:.0f} %"


def print_summary(label: str, summary: dict) -> None:
    print(f"\n=== {label} ===")
    ok = meets_target(summary)
    header = f"{'':14}{'photos':>7}{'produits':>9}" + "".join(f"{LABELS[f]:>10}" for f in FIELDS) + f"{'inventés':>10}"
    print(header)
    rows = [("TOTAL", summary["overall"])] + [(k, v) for k, v in summary["by_kind"].items()]
    for name, b in rows:
        line = f"{name:14}{b['photos']:>7}{b['expected_items']:>9}"
        line += "".join(f"{pct(b[f + '_accuracy']):>10}" for f in FIELDS) + f"{b['invented_items']:>10}"
        print(line)
    print(f"Objectif {TARGET_ACCURACY:.0%} par champ : " + ", ".join(f"{LABELS[f]} {'oui' if ok[f] else 'non'}" for f in FIELDS))
    print(f"JSON invalide : {pct(summary['invalid_json_rate'])} · en panne : {summary['unavailable']}")
    lat = summary["latency_mean_s"]
    print(f"Temps moyen : {'—' if lat is None else f'{lat:.1f} s'} · p95 : "
          f"{'—' if summary['latency_p95_s'] is None else str(round(summary['latency_p95_s'], 1)) + ' s'}")
    if summary["cost_usd"] is not None:
        print(f"Coût de l'essai : {summary['cost_usd']:.3f} $ US ({summary['runs']} photos)")


def cmd_run(args: argparse.Namespace) -> None:
    cases = load_cases(Path(args.annotations))
    if args.kind:
        cases = [c for c in cases if c.kind == args.kind]
    if not cases:
        raise SystemExit("Aucune photo annotée à évaluer.")
    client = load_provider(args.provider, cases)
    photos = Path(args.photos)
    scores, runs, details = [], [], []
    for case in cases:
        record, result = run_case(client, case, photos, args.allow_missing_photos)
        runs.append(record)
        score = score_photo(case, result) if result is not None else failed_score(case)
        scores.append(score)
        details.append({"photo": case.photo, "kind": case.kind, "status": record.status, "detail": record.detail,
                        "missed": score.missed, "invented": score.invented, "errors": score.errors})
        if record.status != "ok":
            print(f"  ! {case.photo} : {record.status} {record.detail}")
        if record.status == "unavailable" and "Clé absente" in record.detail:
            raise SystemExit("Arrêt : sans clé, inutile d'essayer les autres photos.")
    price_in = args.price_in or getattr(client, "price_in", 0.0)
    price_out = args.price_out or getattr(client, "price_out", 0.0)
    summary = summarize(scores, runs, price_in, price_out)
    print_summary(args.label, summary)
    out = Path(args.out or EVAL_DIR / "results" / f"{args.label}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"label": args.label, "provider": args.provider, "summary": summary, "photos": details},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRésultats détaillés : {out}")


def cmd_compare(args: argparse.Namespace) -> None:
    results = [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.files]
    print(f"{'':22}" + "".join(f"{LABELS[f]:>10}" for f in FIELDS) + f"{'inventés':>10}{'JSON inv.':>11}{'temps':>8}{'coût':>9}")
    for r in results:
        s = r["summary"]
        o = s["overall"]
        lat = s["latency_mean_s"]
        cost = s["cost_usd"]
        print(f"{r['label'][:21]:22}" + "".join(f"{pct(o[f + '_accuracy']):>10}" for f in FIELDS)
              + f"{o['invented_items']:>10}{pct(s['invalid_json_rate']):>11}"
              + f"{'—' if lat is None else f'{lat:.1f} s':>8}{'—' if cost is None else f'{cost:.2f} $':>9}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="évalue un fournisseur sur les photos annotées")
    run.add_argument("--provider", required=True, help="oracle | demo | module:fabrique")
    run.add_argument("--label", required=True, help="nom du résultat (ex. modele-a)")
    run.add_argument("--annotations", default=str(EVAL_DIR / "annotations.json"))
    run.add_argument("--photos", default=str(EVAL_DIR / "photos"))
    run.add_argument("--kind", help="ne garder qu'un type de photo (recu, emballage, frigo)")
    run.add_argument("--price-in", type=float, default=0.0, help="$ US par million de jetons d'entrée")
    run.add_argument("--price-out", type=float, default=0.0, help="$ US par million de jetons de sortie")
    run.add_argument("--out", help="fichier de résultats (défaut : data/eval/results/<label>.json)")
    run.add_argument("--allow-missing-photos", action="store_true", help="avec oracle : pas besoin des images")
    run.set_defaults(func=cmd_run)
    comp = sub.add_parser("compare", help="tableau comparatif de plusieurs résultats")
    comp.add_argument("files", nargs="+")
    comp.set_defaults(func=cmd_compare)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
