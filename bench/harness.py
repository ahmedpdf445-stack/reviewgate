"""Before/after harness.

Same inputs, same rules, one variable: the order the queue is read in.

  before  - arrival order (FIFO), which is what a team does by default
  after   - risk order from reviewgate

Both are given the same review budget, so the comparison is honest: neither
side reviews more code, and the harness records how many injected defects each
one actually got in front of a human.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from reviewgate import diffparse, rules, score  # noqa: E402
from reviewgate.triage import STATE_RANK, effort_minutes  # noqa: E402

BUDGETS = (0.10, 0.20, 0.30)
PERMUTATIONS = 400


def load_queue(corpus: str):
    labels = json.load(open(os.path.join(corpus, "labels.json"), encoding="utf-8"))
    by_name = {it["name"]: it for it in labels["items"]}
    items = []
    for fn in sorted(os.listdir(os.path.join(corpus, "queue"))):
        name = fn[:-5]
        text = open(os.path.join(corpus, "queue", fn), encoding="utf-8", errors="replace").read()
        ds = diffparse.parse(text)
        t0 = time.perf_counter()
        a = score.analyse(ds, name=name)
        dt = (time.perf_counter() - t0) * 1000.0
        meta = by_name.get(name, {})
        items.append({"assessment": a, "label": meta.get("label", "unknown"),
                      "defect_class": meta.get("defect_class"), "path": meta.get("path"),
                      "ms": dt, "subject": meta.get("subject", "")})
    return labels, items


def detection_tables(items):
    clean = [it for it in items if it["label"] == "clean"]
    bad = [it for it in items if it["label"] == "defective"]

    # RG010 (production change with no test change) is a base condition of this
    # corpus rather than a defect signal, so it is excluded from "flagged".
    by_class = {}
    for it in bad:
        cls = it["defect_class"]
        b = by_class.setdefault(cls, {"n": 0, "flagged": 0, "blocked": 0, "review": 0, "rules": {}})
        b["n"] += 1
        sig = [f for f in it["assessment"].findings if f.rule_id != "RG010"]
        if sig:
            b["flagged"] += 1
        if it["assessment"].state == "block":
            b["blocked"] += 1
        if it["assessment"].state in ("block", "review"):
            b["review"] += 1
        for f in sig:
            b["rules"][f.rule_id] = b["rules"].get(f.rule_id, 0) + 1

    clean_rules = {}
    for it in clean:
        for rid in set(f.rule_id for f in it["assessment"].findings):
            clean_rules[rid] = clean_rules.get(rid, 0) + 1

    return {
        "clean": {
            "n": len(clean),
            "blocked": sum(1 for it in clean if it["assessment"].state == "block"),
            "review": sum(1 for it in clean if it["assessment"].state == "review"),
            "pass": sum(1 for it in clean if it["assessment"].state == "pass"),
            "rules_fired": dict(sorted(clean_rules.items(), key=lambda kv: -kv[1])),
        },
        "defective": {
            "n": len(bad),
            "flagged": sum(1 for it in bad
                           if [f for f in it["assessment"].findings if f.rule_id != "RG010"]),
            "blocked": sum(1 for it in bad if it["assessment"].state == "block"),
            "in_review_or_block": sum(1 for it in bad if it["assessment"].state in ("block", "review")),
        },
        "by_class": {k: dict(v, rules=dict(sorted(v["rules"].items(), key=lambda kv: -kv[1])))
                     for k, v in sorted(by_class.items())},
    }


def _pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    i = min(len(xs) - 1, max(0, int(round((p / 100.0) * (len(xs) - 1)))))
    return xs[i]


def _select_by_lines(order, line_budget):
    sel, spent = [], 0
    for it in order:
        c = it["assessment"].churn
        if spent + c <= line_budget:
            sel.append(it)
            spent += c
    return sel


def _select_by_minutes(order, minute_budget, model=None):
    sel, spent = [], 0.0
    for it in order:
        c = effort_minutes(it["assessment"], model)
        if spent + c <= minute_budget:
            sel.append(it)
            spent += c
    return sel


def v1_order(items):
    """Version 0.0.1's ordering, reconstructed faithfully so its failure stays
    reproducible instead of becoming an anecdote.

    v0.0.1 folded diff size into the risk score, decided state from the summed
    score, and ordered by (state, summed score, churn) with no notion of review
    cost. The effect: the budget filled with the largest diffs, because being
    large made a diff both riskier and higher-ranked.
    """
    def v1_score(a):
        return a.score + min(8.0, a.churn * 0.02 + a.files * 0.5)

    def v1_state(a):
        if a.blocking_hits or v1_score(a) >= 14.0:
            return "block"
        if v1_score(a) >= 4.0:
            return "review"
        return "pass"

    return sorted(items, key=lambda it: (STATE_RANK.get(v1_state(it["assessment"]), 0),
                                         v1_score(it["assessment"]),
                                         it["assessment"].churn), reverse=True)


def compare_orders(items, fraction=0.20, permutations=200, seed=5):
    """FIFO vs the first design vs the current one, same line budget."""
    rng = random.Random(seed)
    total_churn = sum(it["assessment"].churn for it in items)
    budget = int(total_churn * fraction)
    gate = sorted(items, key=lambda it: (it["assessment"].ceiling,
                                         STATE_RANK.get(it["assessment"].state, 0),
                                         it["assessment"].priority, it["assessment"].signal), reverse=True)
    v1 = v1_order(items)
    out = {"fifo": [], "v1": [], "v2": []}
    for _ in range(permutations):
        arrival = list(items)
        rng.shuffle(arrival)
        for key, order in (("fifo", arrival), ("v1", v1), ("v2", gate)):
            sel = _select_by_lines(order, budget)
            out[key].append(sum(1 for it in sel if it["label"] == "defective"))
    bad = sum(1 for it in items if it["label"] == "defective")
    return {k: {"mean_caught": round(statistics.mean(v), 2),
                "recall": round(statistics.mean(v) / bad, 4)} for k, v in out.items()}


def triage_experiment(items, permutations=PERMUTATIONS, seed=11, budgets=BUDGETS, mode="lines"):
    rng = random.Random(seed)
    n = len(items)
    total_bad = sum(1 for it in items if it["label"] == "defective")
    gate_order = sorted(items, key=lambda it: (it["assessment"].ceiling,
                                               STATE_RANK.get(it["assessment"].state, 0),
                                               it["assessment"].priority, it["assessment"].score),
                        reverse=True)
    total_churn = sum(it["assessment"].churn for it in items)
    results = {str(b): {"fifo": [], "gate": [], "diff": [], "fifo_first": [], "gate_first": [],
                        "fifo_lines": [], "gate_lines": [], "fifo_n": [], "gate_n": []} for b in budgets}

    for _ in range(permutations):
        arrival = list(items)
        rng.shuffle(arrival)
        for b in budgets:
            if mode == "lines":
                lb = int(round(total_churn * b))
                fifo_sel = _select_by_lines(arrival, lb)
                gate_sel = _select_by_lines(gate_order, lb)
                k = len(fifo_sel)
            elif mode == "minutes":
                mb = sum(effort_minutes(it["assessment"]) for it in items) * b
                fifo_sel = _select_by_minutes(arrival, mb)
                gate_sel = _select_by_minutes(gate_order, mb)
                k = len(fifo_sel)
            else:
                k = max(1, int(round(n * b)))
                fifo_sel = arrival[:k]
                gate_sel = gate_order[:k]
            for key, sel in (("fifo", fifo_sel), ("gate", gate_sel)):
                caught = sum(1 for it in sel if it["label"] == "defective")
                lines = sum(it["assessment"].churn for it in sel)
                results[str(b)][key].append(caught)
                results[str(b)][key + "_lines"].append(lines)
                results[str(b)][key + "_n"].append(len(sel))
            results[str(b)]["diff"].append(
                sum(1 for it in gate_sel if it["label"] == "defective")
                - sum(1 for it in fifo_sel if it["label"] == "defective"))
            first_fifo = next((i + 1 for i, it in enumerate(arrival) if it["label"] == "defective"), n)
            first_gate = next((i + 1 for i, it in enumerate(gate_order) if it["label"] == "defective"), n)
            results[str(b)]["fifo_first"].append(first_fifo)
            results[str(b)]["gate_first"].append(first_gate)

    out = {"n": n, "total_defective": total_bad, "permutations": permutations,
           "mode": mode, "total_churn": total_churn, "budgets": {}}
    for b in budgets:
        r = results[str(b)]
        k = max(1, int(round(n * b)))
        out["budgets"][str(b)] = {
            "budget_fraction": b,
            "fifo_mean_caught": round(statistics.mean(r["fifo"]), 2),
            "gate_mean_caught": round(statistics.mean(r["gate"]), 2),
            "fifo_recall": round(statistics.mean(r["fifo"]) / total_bad, 4),
            "gate_recall": round(statistics.mean(r["gate"]) / total_bad, 4),
            "recall_lift_pp": round(100 * (statistics.mean(r["gate"]) - statistics.mean(r["fifo"])) / total_bad, 1),
            "diff_mean": round(statistics.mean(r["diff"]), 2),
            "diff_p05": _pct(r["diff"], 5), "diff_p95": _pct(r["diff"], 95),
            "fifo_precision": round(statistics.mean(r["fifo"]) / max(statistics.mean(r["fifo_n"]), 1), 4),
            "gate_precision": round(statistics.mean(r["gate"]) / max(statistics.mean(r["gate_n"]), 1), 4),
            "mode": mode,
            "fifo_mean_lines": round(statistics.mean(r["fifo_lines"])),
            "gate_mean_lines": round(statistics.mean(r["gate_lines"])),
            "fifo_mean_diffs": round(statistics.mean(r["fifo_n"]), 1),
            "gate_mean_diffs": round(statistics.mean(r["gate_n"]), 1),
            "fifo_first_defect_rank_median": statistics.median(r["fifo_first"]),
            "gate_first_defect_rank_median": statistics.median(r["gate_first"]),
        }
    return out


def base_rate_experiment(items, prevalence=0.05, draws=60, seed=23):
    """At a realistic defect rate the question changes from recall to precision:
    when a reviewer opens the top of the queue, how often is it a real defect?"""
    rng = random.Random(seed)
    clean = [it for it in items if it["label"] == "clean"]
    bad = [it for it in items if it["label"] == "defective"]
    n_bad = max(1, int(round(len(clean) * prevalence / (1 - prevalence))))
    rows = {"fifo": [], "gate": []}
    for _ in range(draws):
        sample = rng.sample(bad, n_bad) + clean
        rng.shuffle(sample)
        k = max(1, int(round(len(sample) * 0.20)))
        gate = sorted(sample, key=lambda it: (it["assessment"].ceiling,
                                              STATE_RANK.get(it["assessment"].state, 0),
                                              it["assessment"].priority), reverse=True)[:k]
        fifo = sample[:k]
        for key, sel in (("fifo", fifo), ("gate", gate)):
            rows[key].append(sum(1 for it in sel if it["label"] == "defective") / k)
    return {
        "prevalence": prevalence, "queue": len(clean) + n_bad, "reviewed": int(round((len(clean) + n_bad) * 0.2)),
        "fifo_precision": round(statistics.mean(rows["fifo"]), 4),
        "gate_precision": round(statistics.mean(rows["gate"]), 4),
        "draws": draws,
    }


def ablation(items, corpus="bench/corpus", permutations=120, budget=0.20):
    """How much of the lift survives when a signal is removed? Reported so the
    reader can see which mechanism is doing the work."""
    original = list(rules.RULES)
    original_policy = dict(score.POLICY)
    variants = {}

    def run(label):
        for it in items:
            text = open(os.path.join(corpus, "queue", it["assessment"].name + ".diff"),
                        encoding="utf-8", errors="replace").read()
            it["assessment"] = score.analyse(diffparse.parse(text), name=it["assessment"].name)
        res = triage_experiment(items, permutations=permutations, budgets=(budget,))
        variants[label] = res["budgets"][str(budget)]

    try:
        run("full")
        rules.RULES = [r for r in original if r.rule_id != "RG010"]
        run("without RG010 (no test-change signal)")
        rules.RULES = list(original)
        score.POLICY["signal_severity"] = 1
        run("ordering includes advisory rules")
        score.POLICY.clear()
        score.POLICY.update(original_policy)
        rules.RULES = [r for r in original if r.severity >= 4]
        run("severity>=4 rules only")
    finally:
        rules.RULES = original
        score.POLICY.clear()
        score.POLICY.update(original_policy)
        for it in items:
            text = open(os.path.join(corpus, "queue", it["assessment"].name + ".diff"),
                        encoding="utf-8", errors="replace").read()
            it["assessment"] = score.analyse(diffparse.parse(text), name=it["assessment"].name)
    return variants


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="bench/corpus")
    ap.add_argument("--out", default="bench/out")
    ap.add_argument("--permutations", type=int, default=PERMUTATIONS)
    ap.add_argument("--skip-ablation", action="store_true")
    ap.add_argument("--mode", default="lines", choices=["lines", "count", "minutes"])
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    labels, items = load_queue(args.corpus)
    det = detection_tables(items)
    tri = triage_experiment(items, permutations=args.permutations, mode=args.mode)
    br = base_rate_experiment(items)
    abl = {} if args.skip_ablation else ablation(items, corpus=args.corpus)
    orders = compare_orders(items)

    times = [it["ms"] for it in items]
    timing = {"diffs": len(times), "total_ms": round(sum(times), 1),
              "mean_ms": round(statistics.mean(times), 2),
              "median_ms": round(statistics.median(times), 2),
              "p95_ms": round(_pct(times, 95), 2),
              "diffs_per_second": round(1000.0 / statistics.mean(times), 1)}

    result = {"corpus": {"repos": labels.get("repos"), "clean": labels["clean"], "mode": args.mode,
                         "defective": labels["defective"], "total": len(items)},
              "detection": det, "triage": tri, "base_rate": br, "ablation": abl,
              "order_comparison": orders, "timing": timing}
    suffix = ("-" + args.tag) if args.tag else ""
    with open(os.path.join(args.out, "results%s.json" % suffix), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)

    print(json.dumps({"detection": det["clean"], "defective": det["defective"],
                      "triage_20": tri["budgets"]["0.2"], "timing": timing}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
