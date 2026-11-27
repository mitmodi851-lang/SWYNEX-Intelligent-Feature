"""Evaluate the analyzer on a labeled dataset and on failure cases.

  python eval/run_eval.py --mock                 # offline keyword baseline
  python eval/run_eval.py --prompt v1            # live API, minimal prompt
  python eval/run_eval.py --prompt v2            # live API, detailed prompt
Writes eval/results_<name>.json and eval/results_<name>.md
"""
import argparse
import json
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from analyzer import MAX_CHARS, analyze_safe, get_client  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIELDS = ["sentiment", "category", "urgency"]


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(mock, prompt):
    client = None if mock else get_client()
    rows, latencies = [], []
    for case in load("dataset.jsonl"):
        t0 = time.time()
        res = analyze_safe(case["input"], client=client, mock=mock, prompt_version=prompt)
        latencies.append(time.time() - t0)
        rows.append((case, res))

    n = len(rows)
    acc = {f: sum(r.get(f) == c[f] for c, r in rows) / n for f in FIELDS}
    exact = sum(all(r.get(f) == c[f] for f in FIELDS) for c, r in rows) / n
    errors = sum(not r["ok"] for _, r in rows)
    flagged = sum(r.get("needs_human_review", False) for _, r in rows)
    wrong = [(c, r) for c, r in rows if r["ok"] and any(r.get(f) != c[f] for f in FIELDS)]

    fails = []
    for case in load("failure_cases.jsonl"):
        text = "x" * (MAX_CHARS + 1) if case["input"] == "__LONG__" else case["input"]
        r = analyze_safe(text, client=client, mock=mock, prompt_version=prompt)
        if case["expect"] == "input_error":
            passed = (not r["ok"]) and r["error_type"] == "invalid_input"
        elif case["expect"] == "flag_review":
            passed = r["ok"] and r["needs_human_review"]
        else:
            passed = r["ok"]
        fails.append((case, r, passed))

    return {
        "mode": "mock-baseline" if mock else f"live-{prompt}",
        "n": n, "accuracy": acc, "exact_match": exact, "errors": errors,
        "flagged_for_review": flagged, "avg_latency_s": sum(latencies) / n,
        "confusion_category": {f"{k[0]} -> {k[1]}": v for k, v in
                               Counter((c["category"], r.get("category")) for c, r in rows if r["ok"]).items()},
        "misclassified": [{"id": c["id"], "input": c["input"],
                           "expected": {f: c[f] for f in FIELDS},
                           "got": {f: r.get(f) for f in FIELDS}} for c, r in wrong],
        "failure_cases": [{"id": c["id"], "type": c["type"], "expect": c["expect"], "passed": p,
                           "ok": r["ok"], "error_type": r.get("error_type"),
                           "flagged": r.get("needs_human_review"), "reasons": r.get("review_reasons")}
                          for c, r, p in fails],
    }


def to_markdown(res):
    md = [f"# Evaluation: {res['mode']}", "",
          f"Dataset size: {res['n']} labeled examples", "",
          "| Metric | Score |", "|---|---|"]
    for f in FIELDS:
        md.append(f"| {f} accuracy | {res['accuracy'][f]:.0%} |")
    md += [f"| exact match (all 3 fields) | {res['exact_match']:.0%} |",
           f"| items flagged for human review | {res['flagged_for_review']}/{res['n']} |",
           f"| errors | {res['errors']} |",
           f"| avg latency | {res['avg_latency_s']:.2f}s |", "",
           "## Failure-case checks", "", "| ID | Type | Expected | Result |", "|---|---|---|---|"]
    for f in res["failure_cases"]:
        md.append(f"| {f['id']} | {f['type']} | {f['expect']} | {'PASS' if f['passed'] else 'FAIL'} |")
    md += ["", "## Misclassified examples", ""]
    for m in res["misclassified"]:
        md.append(f"- **#{m['id']}** \"{m['input']}\"  \n  expected {m['expected']}, got {m['got']}")
    return "\n".join(md)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--prompt", default="v2", choices=["v1", "v2"])
    a = ap.parse_args()
    result = run(a.mock, a.prompt)
    name = "mock_baseline" if a.mock else f"live_{a.prompt}"
    with open(os.path.join(HERE, f"results_{name}.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    report = to_markdown(result)
    with open(os.path.join(HERE, f"results_{name}.md"), "w", encoding="utf-8") as f:
        f.write(report)
    print(report)
