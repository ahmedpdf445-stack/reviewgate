"""Generate the markdown tables used in the README and the technical document,
straight from the results JSON, so the numbers in the docs cannot drift from the
numbers the harness produced.

  python3 -m bench.report_tables
"""
from __future__ import annotations

import json
import os

CORPORA = [
    ("A", "bench/out/results-A.json", "A - tuning corpus (flask, requests, django)"),
    ("B", "bench/out/results-B.json", "B - held-out (httpx)"),
    ("C", "bench/out/results-C.json", "C - second validation (starlette)"),
    ("D", "bench/out/results-D.json", "D - untouched validation (click)"),
]
MODES = [("lines", "bench/out/results-{t}.json"), ("minutes", "bench/out/results-M{t}.json")]


def pct(x):
    return "%.1f%%" % (100 * x)


def main() -> int:
    out = []
    out.append("### Ordering comparison at 20% of review capacity (same budget for all three)\n")
    out.append("| corpus | arrival order (FIFO) | v0.0.1 ordering | v0.1.0 ordering |")
    out.append("|---|---|---|---|")
    for tag, path, label in CORPORA:
        d = json.load(open(path, encoding="utf-8"))
        o = d["order_comparison"]
        out.append("| %s | %d defects (%s) | %d defects (%s) | %d defects (%s) |" % (
            label, o["fifo"]["mean_caught"], pct(o["fifo"]["recall"]),
            o["v1"]["mean_caught"], pct(o["v1"]["recall"]),
            o["v2"]["mean_caught"], pct(o["v2"]["recall"])))

    for mode, tmpl in MODES:
        out.append("\n### Before/after, %s budget\n" % ("review-line" if mode == "lines" else "reviewer-minute"))
        out.append("| corpus | budget | FIFO caught | gate caught | lift | FIFO precision | gate precision |")
        out.append("|---|---|---|---|---|---|---|")
        for tag, path, label in CORPORA:
            mp = tmpl.format(t=tag)
            if not os.path.exists(mp):
                continue
            d = json.load(open(mp, encoding="utf-8"))
            for frac, v in sorted(d["triage"]["budgets"].items()):
                out.append("| %s | %d%% | %d (%s) | %d (%s) | +%.1f pp | %s | %s |" % (
                    label, round(float(frac) * 100), v["fifo_mean_caught"], pct(v["fifo_recall"]),
                    v["gate_mean_caught"], pct(v["gate_recall"]), v["recall_lift_pp"],
                    pct(v["fifo_precision"]), pct(v["gate_precision"])))

    d = json.load(open("bench/out/results-A.json", encoding="utf-8"))
    out.append("\n### Detection by injected defect class (corpus A)\n")
    out.append("| defect class | injected | flagged at severity 4+ | blocked |")
    out.append("|---|---|---|---|")
    for cls, v in sorted(d["detection"]["by_class"].items(), key=lambda kv: -kv[1]["n"]):
        out.append("| %s | %d | %d | %d |" % (cls, v["n"], v["review"], v["blocked"]))
    cd = d["detection"]
    out.append("| **total** | **%d** | **%d** | **%d** |" % (
        cd["defective"]["n"], cd["defective"]["in_review_or_block"], cd["defective"]["blocked"]))
    out.append("\nFalse blocks on real merged commits: **%d of %d** (corpus A), **%d of %d** (B), **%d of %d** (C)." % (
        cd["clean"]["blocked"], cd["clean"]["n"],
        json.load(open("bench/out/results-B.json"))["detection"]["clean"]["blocked"],
        json.load(open("bench/out/results-B.json"))["detection"]["clean"]["n"],
        json.load(open("bench/out/results-C.json"))["detection"]["clean"]["blocked"],
        json.load(open("bench/out/results-C.json"))["detection"]["clean"]["n"]))
    out.append("\nClassifier throughput: %.2f ms per diff mean, %.2f ms p95, %.0f diffs/second (single core, corpus A)." % (
        d["timing"]["mean_ms"], d["timing"]["p95_ms"], d["timing"]["diffs_per_second"]))
    br = d["base_rate"]
    out.append("At a realistic %d%% defect rate, precision of the reviewed set: %.1f%% (FIFO) vs %.1f%% (gate)." % (
        round(br["prevalence"] * 100), 100 * br["fifo_precision"], 100 * br["gate_precision"]))
    text = "\n".join(out) + "\n"
    with open("bench/out/tables.md", "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
