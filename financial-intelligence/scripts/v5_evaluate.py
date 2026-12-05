"""Run V5 synthetic regression and local-provider ablations from the project root."""
import argparse
import json
import os
from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

from api.living import route_provider
from api.mission import _events
from scoring.assistant import Assistant, Question
from scoring.language_v5 import ExperimentalRetriever, adaptive_understanding
from scoring.local_ai import InferenceFailure, OfflineEncoder
from scoring.nlp import analyze
from scoring.transactions import prepare_transactions
from scripts.v2_evaluate import HELDOUT, ROOT, _safe_numbers, example_workspace

CASES = ROOT / "fixtures" / "v5_synthetic_eval.jsonl"
REPORTS = ROOT / "outputs" / "v5_tunisian_intelligence" / "reports"


def labels(pairs):
    tp = sum(len(set(actual) & set(expected)) for actual, expected in pairs)
    predicted = sum(len(set(actual)) for actual, _ in pairs)
    relevant = sum(len(set(expected)) for _, expected in pairs)
    precision, recall = (tp / predicted if predicted else 0), (tp / relevant if relevant else 0)
    return {"cases": len(pairs), "exact": sum(set(actual) == set(expected) for actual, expected in pairs),
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0,
            "abstained": sum(not actual for actual, _ in pairs),
            "incorrect_accepted": sum(bool(actual) and set(actual) != set(expected) for actual, expected in pairs)}


def check_provider(model):
    try:
        response = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2, trust_env=False)
        response.raise_for_status()
        return any(item["name"] == model for item in response.json()["models"])
    except (httpx.HTTPError, ValueError, KeyError):
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("qwen2.5:3b", "ministral-3:3b"))
    parser.add_argument("--tunbert", type=Path)
    parser.add_argument("--e5", type=Path)
    parser.add_argument("--threshold", type=float, default=.8)
    parser.add_argument("--margin", type=float, default=.05)
    args = parser.parse_args()
    os.environ["JISRA_MISSION_CONTROL"] = "1"
    REPORTS.mkdir(parents=True, exist_ok=True)
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]
    historical = [json.loads(line) for line in HELDOUT.read_text(encoding="utf-8").splitlines()]
    workspace = example_workspace()
    provider_enabled = args.model and check_provider(args.model)
    rows, operations = [], []
    for item in cases:
        text = item["text"]
        started = perf_counter()
        base = analyze(text)
        base_ms = round((perf_counter() - started) * 1000, 3)
        if item["task"] == "transaction":
            started = perf_counter()
            preview = prepare_transactions(workspace, text)
            actual = [[entry.kind, entry.amount_millimes, entry.payment] for entry in preview.operations]
            operations.append({"id": item["id"], "locale": item["locale"], "expected": item["operations"], "actual": actual,
                               "base_explicit_amounts": [entry.amount_millimes for entry in base.entities if entry.amount_millimes is not None],
                               "latency_ms": round((perf_counter() - started) * 1000, 3)})
            continue
        started = perf_counter()
        adaptive, route = adaptive_understanding(text)
        adaptive_ms = round((perf_counter() - started) * 1000, 3)
        candidate, provider_error, usage = None, None, None
        if provider_enabled:
            try:
                candidate = route_provider(text, args.model)
            except InferenceFailure as error:
                provider_error = error.reason
            log = _events[0]
            usage = log.get("usage")
        use_provider = not adaptive.intents and adaptive.mode != "state_change"
        selected = Assistant().respond(workspace, Question(text=text), understanding=adaptive,
                                       routed=candidate if use_provider else None,
                                       attempted=bool(use_provider and provider_enabled))
        rows.append({"id": item["id"], "locale": item["locale"], "expected": item["intents"], "baseline": base.intents,
                     "fuzzy": adaptive.intents, "provider": [candidate] if candidate not in (None, "unknown") else [],
                     "selected": selected.intents, "provider_error": provider_error, "provider_usage": usage,
                     "provider_called": bool(provider_enabled), "selected_uses_provider": use_provider and bool(provider_enabled),
                     "provider_valid": bool(provider_enabled and not provider_error), "route": route, "source": selected.source,
                     "expected_amounts": item["amounts"], "amounts": selected.mentioned_amounts_millimes,
                     "tools": [tool.tool for tool in selected.tools], "grounded": _safe_numbers(selected),
                     "baseline_ms": base_ms, "fuzzy_ms": adaptive_ms})

    def summarize(name):
        summary = labels([(row[name], row["expected"]) for row in rows])
        summary["by_language"] = {locale: labels([(row[name], row["expected"]) for row in rows if row["locale"] == locale])
                                  for locale in sorted(set(row["locale"] for row in rows))}
        return summary

    def embedding(family, path):
        if path is None:
            return {"status": "not_executed", "reason": "No approved local snapshot and no optional encoder runtime"}
        adapter = ExperimentalRetriever(OfflineEncoder(family, path), threshold=args.threshold, margin=args.margin)
        reference = {item["id"]: item["text"] for item in cases}
        samples = []
        for row in rows:
            intent, _ = adapter.classify(reference[row["id"]])
            samples.append(([intent] if intent else [], row["expected"]))
        return {"status": "executed_experiment", "scores": labels(samples), "threshold": args.threshold,
                "margin": args.margin, "calibration": "Explicit development settings, not a probability"}

    report = {
        "corpus": "New hand-authored synthetic examples. Historical 80-case set is a regression corpus, not an untouched holdout.",
        "historical": labels([(analyze(item["text"]).intents, item["expected_intents"]) for item in historical]),
        "E0": summarize("baseline") | {"median_nlp_ms": median(row["baseline_ms"] for row in rows)},
        "E1": summarize("fuzzy") | {"median_nlp_ms": median(row["fuzzy_ms"] for row in rows),
                                   "implementation": "RapidFuzz" if find_spec("rapidfuzz") else "stdlib SequenceMatcher"},
        "E2": embedding("tunbert", args.tunbert), "E3": embedding("multilingual-e5-small", args.e5),
        "E4": (summarize("provider") | {"status": "executed", "model": args.model, "actual_calls": len(rows),
               "valid_structured": sum(row["provider_valid"] for row in rows),
               "failures": dict(Counter(row["provider_error"] for row in rows if row["provider_error"])),
               "ministral": "not_executed" if args.model != "ministral-3:3b" else "executed",
               "input_tokens": sum((row["provider_usage"] or {}).get("input_tokens") or 0 for row in rows),
               "output_tokens": sum((row["provider_usage"] or {}).get("output_tokens") or 0 for row in rows),
               "usage_cases": sum(row["provider_usage"] is not None for row in rows)})
               if provider_enabled else {"status": "not_executed", "actual_calls": 0},
        "E5": summarize("selected") | {"provider_candidates_reused_from_E4": sum(row["selected_uses_provider"] for row in rows),
                                       "provider_requests_avoided": sum(not row["selected_uses_provider"] for row in rows)
                                       if provider_enabled else None,
                                       "grounded": sum(row["grounded"] for row in rows),
                                       "exact_monetary_entities": sum(row["amounts"] == row["expected_amounts"] for row in rows),
                                       "fallback": sum(row["source"] == "fallback" for row in rows)},
        "rows": rows,
    }
    (REPORTS / "ABLATION_RESULTS.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    def operation_metrics(items):
        matched = [(actual, expected) for row in items for actual, expected in zip(row["actual"], row["expected"])]
        return {"cases": len(items), "exact": sum(row["actual"] == row["expected"] for row in items),
                "expected_operations": sum(len(row["expected"]) for row in items),
                "proposed_operations": sum(len(row["actual"]) for row in items),
                "monetary_matches": sum(a[1] == b[1] for a, b in matched),
                "payment_matches": sum(a[2] == b[2] for a, b in matched),
                "classification_matches": sum(a[0] == b[0] for a, b in matched),
                "full_abstentions": sum(not row["actual"] for row in items)}
    extraction = {"scope": "Deterministic transaction preparation on synthetic examples.",
                  "aggregate": operation_metrics(operations),
                  "by_language": {locale: operation_metrics([row for row in operations if row["locale"] == locale])
                                  for locale in sorted(set(row["locale"] for row in operations))}, "rows": operations}
    (REPORTS / "ARABIZI_EVALUATION.json").write_text(json.dumps(extraction, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"baseline": report["E0"]["exact"], "fuzzy": report["E1"]["exact"], "selected": report["E5"]["exact"],
                      "provider": report["E4"], "operations": extraction["aggregate"]}))


if __name__ == "__main__":
    main()
