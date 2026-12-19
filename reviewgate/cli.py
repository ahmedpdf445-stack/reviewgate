"""Command line interface.

    reviewgate rules                          list every rule and its severity
    reviewgate scan  <diff>...                assess one or more diffs
    reviewgate gate  <diff> [--approvals D]   decide, exit 2 on block
    reviewgate triage <dir> --budget-count N  order a queue under a budget
    reviewgate approve <diff> --approver X --ack RG013
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from . import diffparse, report, score
from . import rules as R
from .triage import rank


def _load(path: str):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return diffparse.parse(fh.read())


def _collect(paths: list[str]) -> list[str]:
    out = []
    for p in paths:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "*.diff"))))
        else:
            out.append(p)
    return out


def cmd_rules(args) -> int:
    print("| rule | severity | category | blocking | title |")
    print("|---|---|---|---|---|")
    for r in R.RULES:
        print("| %s | %d | %s | %s | %s |" % (r.rule_id, r.severity, r.category,
                                              "yes" if r.blocking else "", r.title))
    return 0


def cmd_scan(args) -> int:
    files = _collect(args.paths)
    if not files:
        print("no diff files found", file=sys.stderr)
        return 3
    out = []
    for p in files:
        a = score.analyse(_load(p), name=os.path.basename(p))
        out.append(a)
        if args.json:
            continue
        print(report.assessment_md(a))
        print()
    if args.json:
        print(json.dumps([report.assessment_json(a) for a in out], indent=2))
    return 0


def cmd_gate(args) -> int:
    a = score.analyse(_load(args.diff), name=os.path.basename(args.diff))
    state, note = score.apply_approval(a, args.approvals)
    if args.json:
        print(json.dumps(dict(report.assessment_json(a), state=state, approval_note=note), indent=2))
    else:
        print("diff:  %s" % a.name)
        print("sha:   %s" % a.sha)
        print("state: %s   score: %.2f" % (state.upper(), a.score))
        for r in a.reasons:
            print("  reason: %s" % r)
        if note:
            print("  approval: %s" % note)
        for f in a.findings[:args.max_findings]:
            print("  %-6s sev%d %s:%s  %s" % (f.rule_id, f.severity, f.path, f.line or "-", f.evidence[:90]))
    return score.EXIT_CODES.get(state, 2)


def cmd_triage(args) -> int:
    files = _collect(args.paths)
    items = []
    for p in files:
        items.append(score.analyse(_load(p), name=os.path.basename(p)))
    res = rank(items, strategy=args.strategy, budget_count=args.budget_count,
               budget_minutes=args.budget_minutes)
    if args.json:
        print(json.dumps(report.triage_json(res), indent=2))
    else:
        print(report.triage_md(res))
    return 0


def cmd_approve(args) -> int:
    a = score.analyse(_load(args.diff), name=os.path.basename(args.diff))
    ack = list(args.ack or [])
    if not ack and a.blocking_hits:
        ack = list(a.blocking_hits)
    p = score.write_approval(args.dir, a.sha, args.approver, args.note or "", ack)
    print("wrote %s" % p)
    print("bound to sha %s, covering %s" % (a.sha, ", ".join(sorted(ack)) or "nothing"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reviewgate", description="review-capacity triage for diffs")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("rules", help="list rules")
    s.set_defaults(fn=cmd_rules)

    s = sub.add_parser("scan", help="assess diffs")
    s.add_argument("paths", nargs="+")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("gate", help="gate one diff; exit 2 when blocked")
    s.add_argument("diff")
    s.add_argument("--approvals", default=None)
    s.add_argument("--max-findings", type=int, default=12)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_gate)

    s = sub.add_parser("triage", help="order a queue under a budget")
    s.add_argument("paths", nargs="+")
    s.add_argument("--budget-count", type=int, default=None)
    s.add_argument("--budget-minutes", type=float, default=None)
    s.add_argument("--strategy", default="risk", choices=["priority", "risk", "fifo"])
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_triage)

    s = sub.add_parser("approve", help="record a human approval for one diff hash")
    s.add_argument("diff")
    s.add_argument("--approver", required=True)
    s.add_argument("--note", default="")
    s.add_argument("--ack", action="append", default=None)
    s.add_argument("--dir", default=".reviewgate/approvals")
    s.set_defaults(fn=cmd_approve)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
