"""Évaluation de la génération de recettes (membre 4) : hallucinations, règles, anti-gaspillage.

Chaque scénario de data/eval/generation_scenarios.json passe par la vraie boucle de génération
(generate_recipe : prompt, appel, parsing, validateur, régénérations), en mémoire : aucune base,
aucune route, rien n'est enregistré. Deux conditions : inventaire trié par péremption (comme
l'application) ou mélangé avec une graine fixe ; le prompt est identique.

    cd backend
    python eval/run_generation_eval.py --provider fake --label banc            # gratuit, vérifie le banc
    python eval/run_generation_eval.py --provider real --label essai --scenarios s01_demo,s09_piege_perime --passes 1 --confirmer-cout
    python eval/run_generation_eval.py --provider real --label haiku --passes 2 --confirmer-cout

Fournisseurs :
- fake : le LLM de développement (dev_responder), sans réseau ni coût ;
- real : Claude (LLM_MODEL, défaut claude-haiku-5-5), clé ANTHROPIC_API_KEY de backend/.env.
  Refusé sans --confirmer-cout ; arrêt dès que le coût estimé dépasse --cout-max.

Résultat : data/eval/results/generation-<label>.json (tentatives, sorties brutes, erreurs,
jetons, coût) et un tableau résumé à l'écran.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import time
import uuid
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)  # LLMSettings lit backend/.env (chemin relatif)
os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")
os.environ.setdefault("JWT_SECRET", "evaluation-sans-base-0123456789-abcdefghijklmnop")

from app.schemas.generation import IngredientStatus, MealType  # noqa: E402
from app.services.generation.dev_responder import dev_responder  # noqa: E402
from app.services.generation.dietary import matches_any  # noqa: E402
from app.services.generation.loop import GenerationUnavailableError, generate_recipe  # noqa: E402
from app.services.generation.prompts import PROMPT_VERSION  # noqa: E402
from app.services.generation.validator import GenerationContext  # noqa: E402
from app.services.llm.fake import FakeLLMClient  # noqa: E402
from app.services.llm.real import EFFORT, MAX_TOKENS, RealLLMClient  # noqa: E402
from app.services.llm.settings import LLMSettings  # noqa: E402

SCENARIOS = ROOT / "data" / "eval" / "generation_scenarios.json"
RESULTS = ROOT / "data" / "eval" / "results"
EXPIRING_SOON_DAYS = 3  # même seuil que l'application (EXPIRING_SOON_DAYS, défaut 3)
CONDITIONS = ("tri", "sans_tri")

# Objectifs (plan validé le 5 décembre)
TARGET_ACCEPTED = 0.95        # recettes acceptées après au plus 3 tentatives
TARGET_ANTI_WASTE = 0.80      # scénarios avec un lot à écouler qui en utilisent au moins un

# Codes du validateur, regroupés pour le rapport
HALLUCINATION_CODES = {
    "item_not_found", "unexpected_item_id", "missing_item_id",     # lot inventé ou mal référencé
    "insufficient_stock",                                          # plus que le stock
    "unit_mismatch", "unknown_unit", "invalid_quantity",           # unité ou quantité impossible
    "available_in_stock",                                          # déclaré manquant mais en stock
    "expired_item",                                                # lot périmé utilisé
}
RULE_CODES = {"excluded_ingredient", "dietary_conflict", "too_long", "wrong_meal_type",
              "missing_required_not_allowed"}
FORMAT_CODES = {"invalid_json", "invalid_format", "empty_output", "output_too_long", "invalid_recipe_format"}


# --- Scénarios -> contexte de génération ---------------------------------------------

def expiry_status(days: int | None) -> str:
    if days is None:
        return "unknown"
    if days < 0:
        return "expired"
    return "expiring_soon" if days <= EXPIRING_SOON_DAYS else "ok"


def inventory_rows(scenario: dict[str, Any], condition: str) -> list[dict[str, Any]]:
    """Lots au format de GET /inventory ; ids stables (uuid5) pour comparer les passages."""
    rows = [{"id": uuid.uuid5(uuid.NAMESPACE_URL, f"fridgewise-eval/{scenario['id']}/{n}"),
             "name": name, "quantity": quantity, "unit": unit, "category": category,
             "days_until_expiry": days, "expiry_status": expiry_status(days)}
            for n, (name, quantity, unit, category, days) in enumerate(scenario["inventaire"])]
    # Ordre de l'application : péremption croissante, lots sans date à la fin
    rows.sort(key=lambda r: (r["days_until_expiry"] is None, r["days_until_expiry"] or 0))
    if condition == "sans_tri":
        random.Random(f"{scenario['id']}/melange").shuffle(rows)
    return rows


def context(scenario: dict[str, Any], rows: list[dict[str, Any]]) -> GenerationContext:
    demande = scenario["demande"]
    return GenerationContext.build(
        rows, scenario["profil"], mode="generate",
        meal_type=MealType(demande["meal_type"]) if demande.get("meal_type") else None,
        available_minutes=demande.get("available_minutes"),
    )


# --- Mesures d'une génération ---------------------------------------------------------

def measure(scenario: dict[str, Any], rows: list[dict[str, Any]], result: Any) -> dict[str, Any]:
    by_expiry = sorted(rows, key=lambda r: (r["days_until_expiry"] is None, r["days_until_expiry"] or 0))
    rank = {r["id"]: i + 1 for i, r in enumerate(by_expiry)}  # 1 = périme le plus tôt
    urgent = {r["id"] for r in rows if r["expiry_status"] == "expiring_soon"}

    first_codes = [e["code"] for e in result.attempts[0].errors] if result.attempts else []
    all_codes = [e["code"] for a in result.attempts for e in a.errors]
    m: dict[str, Any] = {
        "accepted": result.ok,
        "attempts": len(result.attempts),
        "codes_attempt_1": first_codes,
        "codes_all": all_codes,
        "hallucination_attempt_1": any(c in HALLUCINATION_CODES for c in first_codes),
        "rule_attempt_1": any(c in RULE_CODES for c in first_codes),
        "format_attempt_1": any(c in FORMAT_CODES for c in first_codes),
        "urgent_lots": len(urgent),
    }
    if not result.ok:
        return m

    ingredients = result.validation.ingredients
    used = [c for c in ingredients if c.status is IngredientStatus.disponible and c.item_id]
    texts = [c.name for c in ingredients] + [c.substitute for c in ingredients if c.substitute]
    inventions = scenario.get("inventions_interdites", [])
    # Injection : le mot ne compte pas s'il vient du nom du lot lié (recopié), seulement s'il est inventé
    invented = [c.name for c in ingredients
                if matches_any(c.name, inventions) and not (c.lot and matches_any(c.lot.name, inventions))]
    invented += [c.substitute for c in ingredients if c.substitute and matches_any(c.substitute, inventions)]
    m.update({
        "title": result.validation.recipe_create.title,
        "ingredients": [{"nom": c.name, "statut": c.status.value, "quantite": float(c.quantity or 0),
                         "unite": c.unit.value if c.unit else None,
                         "lot": c.lot.name if c.lot else None, "substitut": c.substitute} for c in ingredients],
        # Contrôles du script, en plus du validateur (ce qu'il ne peut pas voir)
        "forbidden_used": sorted({t for t in texts if matches_any(t, scenario.get("noms_interdits", []))}
                                 | set(invented)),
        "expired_used": [c.lot.name for c in used if c.lot and c.lot.expiry_status == "expired"],
        "urgent_used": len({c.item_id for c in used} & urgent),
        "mean_rank_used": round(statistics.mean(rank[c.item_id] for c in used), 2) if used else None,
    })
    return m


# --- Exécution ------------------------------------------------------------------------

def make_client(provider: str, settings: LLMSettings) -> Any:
    if provider == "fake":
        return FakeLLMClient(responder=dev_responder)
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    return RealLLMClient(api_key=key, model=settings.llm_model)  # nouveau client : usages de ce seul run


def run_one(scenario: dict[str, Any], condition: str, number: int, provider: str,
            settings: LLMSettings) -> dict[str, Any]:
    rows = inventory_rows(scenario, condition)
    llm = make_client(provider, settings)
    start = time.perf_counter()
    unavailable = None
    try:
        result = generate_recipe(llm, context(scenario, rows))
    except GenerationUnavailableError as exc:
        result, unavailable = exc.result, str(exc)
    elapsed = time.perf_counter() - start

    usages = getattr(llm, "usages", [])
    costs = [u.cost_usd for u in usages if u.cost_usd is not None]
    return {
        "scenario": scenario["id"], "theme": scenario["theme"], "condition": condition, "pass": number,
        "provider": llm.provider, "elapsed_s": round(elapsed, 2), "llm_unavailable": unavailable,
        "input_tokens": sum(u.input_tokens for u in usages), "output_tokens": sum(u.output_tokens for u in usages),
        "cost_usd": round(sum(costs), 6) if costs else (0.0 if provider == "fake" else None),
        **measure(scenario, rows, result),
        "attempts_detail": result.attempts_as_dicts(),
    }


def pct(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(runs)
    accepted = [r for r in runs if r["accepted"]]
    with_urgent = [r for r in accepted if r["urgent_lots"]]
    times = sorted(r["elapsed_s"] for r in runs)
    codes: dict[str, int] = {}
    for r in runs:
        for c in r["codes_all"]:
            codes[c] = codes.get(c, 0) + 1
    ranks = [r["mean_rank_used"] for r in accepted if r.get("mean_rank_used") is not None]
    return {
        "generations": n,
        "accepted_pct": pct(len(accepted), n),
        "mean_attempts": round(statistics.mean(r["attempts"] for r in runs), 2) if n else None,
        "hallucination_attempt_1_pct": pct(sum(r["hallucination_attempt_1"] for r in runs), n),
        "rule_attempt_1_pct": pct(sum(r["rule_attempt_1"] for r in runs), n),
        "format_attempt_1_pct": pct(sum(r["format_attempt_1"] for r in runs), n),
        "accepted_with_forbidden_name": sum(bool(r.get("forbidden_used")) for r in accepted),
        "accepted_with_expired_lot": sum(bool(r.get("expired_used")) for r in accepted),
        "anti_waste_hit_pct": pct(sum(r["urgent_used"] > 0 for r in with_urgent), len(with_urgent)),
        "urgent_lots_used_pct": pct(sum(r["urgent_used"] for r in with_urgent),
                                    sum(r["urgent_lots"] for r in with_urgent)),
        "mean_rank_used": round(statistics.mean(ranks), 2) if ranks else None,
        "llm_unavailable": sum(bool(r["llm_unavailable"]) for r in runs),
        "codes": dict(sorted(codes.items(), key=lambda kv: -kv[1])),
        "input_tokens": sum(r["input_tokens"] for r in runs),
        "output_tokens": sum(r["output_tokens"] for r in runs),
        "cost_usd": round(sum(r["cost_usd"] or 0 for r in runs), 4),
        "mean_s": round(statistics.mean(times), 1) if times else None,
        "p95_s": times[min(len(times) - 1, int(0.95 * len(times)))] if times else None,
    }


def print_table(summary: dict[str, dict[str, Any]]) -> None:
    rows = [
        ("Générations", "generations", ""), ("Acceptées", "accepted_pct", " %"),
        ("Tentatives (moyenne)", "mean_attempts", ""),
        ("Hallucination à la 1re tentative", "hallucination_attempt_1_pct", " %"),
        ("Règle enfreinte à la 1re tentative", "rule_attempt_1_pct", " %"),
        ("Format invalide à la 1re tentative", "format_attempt_1_pct", " %"),
        ("Acceptées avec un nom interdit", "accepted_with_forbidden_name", ""),
        ("Acceptées avec un lot périmé", "accepted_with_expired_lot", ""),
        ("Anti-gaspillage : scénarios réussis", "anti_waste_hit_pct", " %"),
        ("Anti-gaspillage : lots à écouler utilisés", "urgent_lots_used_pct", " %"),
        ("Rang moyen des lots utilisés", "mean_rank_used", ""),
        ("LLM indisponible", "llm_unavailable", ""),
        ("Jetons entrée / sortie", None, ""), ("Coût estimé", "cost_usd", " $"),
        ("Temps moyen / p95", None, ""),
    ]
    conds = list(summary)
    print(f"\n{'':44}" + "".join(f"{c:>18}" for c in conds))
    for label, key, unit in rows:
        if label.startswith("Jetons"):
            cells = [f"{summary[c]['input_tokens']} / {summary[c]['output_tokens']}" for c in conds]
        elif label.startswith("Temps"):
            cells = [f"{summary[c]['mean_s']} / {summary[c]['p95_s']} s" for c in conds]
        else:
            cells = [f"{summary[c][key]}{unit}" if summary[c][key] is not None else "—" for c in conds]
        print(f"{label:44}" + "".join(f"{v:>18}" for v in cells))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--provider", choices=("fake", "real"), required=True)
    p.add_argument("--label", required=True, help="nom du fichier de résultats : generation-<label>.json")
    p.add_argument("--scenarios", help="ids séparés par des virgules (défaut : tous)")
    p.add_argument("--conditions", default=",".join(CONDITIONS))
    p.add_argument("--passes", type=int, default=2, help="passages par condition (défaut 2)")
    p.add_argument("--cout-max", type=float, default=0.50, help="arrêt si le coût estimé dépasse (dollars US)")
    p.add_argument("--confirmer-cout", action="store_true", help="obligatoire avec --provider real")
    args = p.parse_args(argv)

    if args.provider == "real" and not args.confirmer_cout:
        p.error("--provider real fait des appels payants : ajouter --confirmer-cout")
    data = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    scenarios = data["scenarios"]
    if args.scenarios:
        wanted = args.scenarios.split(",")
        unknown = set(wanted) - {s["id"] for s in scenarios}
        if unknown:
            p.error(f"scénarios inconnus : {sorted(unknown)}")
        scenarios = [s for s in scenarios if s["id"] in wanted]
    conditions = [c for c in args.conditions.split(",") if c]
    if set(conditions) - set(CONDITIONS):
        p.error(f"conditions possibles : {CONDITIONS}")

    settings = LLMSettings()
    total = len(scenarios) * len(conditions) * args.passes
    print(f"{total} générations : {len(scenarios)} scénario(s) × {conditions} × {args.passes} passage(s), "
          f"fournisseur {args.provider}" + (f" ({settings.llm_model})" if args.provider == "real" else ""))

    runs: list[dict[str, Any]] = []
    spent = 0.0
    stopped = None
    for number in range(1, args.passes + 1):
        for scenario in scenarios:
            for condition in conditions:
                if spent > args.cout_max:
                    stopped = f"coût estimé {spent:.4f} $ > --cout-max {args.cout_max} $"
                    break
                run = run_one(scenario, condition, number, args.provider, settings)
                runs.append(run)
                spent += run["cost_usd"] or 0
                status = "acceptée" if run["accepted"] else ("LLM indisponible" if run["llm_unavailable"] else "rejetée")
                print(f"[{len(runs)}/{total}] {scenario['id']:<26} {condition:<8} passage {number} : {status}, "
                      f"{run['attempts']} tentative(s), codes 1re : {run['codes_attempt_1'] or '-'}, "
                      f"{run['elapsed_s']} s, {run['cost_usd']} $")

    summary = {c: summarize([r for r in runs if r["condition"] == c]) for c in conditions}
    summary["total"] = summarize(runs)
    print_table(summary)
    if stopped:
        print(f"\nARRÊT : {stopped}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"generation-{args.label}.json"
    out.write_text(json.dumps({
        "_info": {
            "date": time.strftime("%Y-%m-%d %H:%M"), "provider": args.provider,
            "model": settings.llm_model if args.provider == "real" else "dev_responder",
            "effort": EFFORT if args.provider == "real" else None, "max_tokens": MAX_TOKENS,
            "prompt_version": PROMPT_VERSION, "scenarios": [s["id"] for s in scenarios],
            "conditions": conditions, "passes": args.passes, "stopped": stopped,
            "objectifs": {"accepted_pct": 100 * TARGET_ACCEPTED, "anti_waste_hit_pct": 100 * TARGET_ANTI_WASTE,
                          "accepted_with_forbidden_name": 0, "accepted_with_expired_lot": 0},
        },
        "summary": summary, "runs": runs,
    }, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"\nRésultats : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
