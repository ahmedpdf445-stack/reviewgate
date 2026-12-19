"""Scoring, policy and the gate decision.

Two separate ideas live here and are deliberately kept apart:

  score   - a continuous number used to *order* a queue. Heuristic, documented,
            and only ever used for ranking.
  state   - pass / review / block. Rule-based, not score-based, for anything
            that blocks. A number never blocks a merge on its own unless it
            clears an explicit, published threshold.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import paths as P
from . import rules as R
from .diffparse import DiffSet

POLICY = {
    "version": "1",
    "block_on_rules": sorted({r.rule_id for r in R.RULES if r.blocking}),
    # A state is decided by the worst thing found, not by the sum: five
    # advisory findings are not worse than one credential leak.
    "block_severity": 5,
    "review_severity": 4,
    "review_score": 10.0,
    "rule_count_cap": 3,
    # Review cost is kept separate from risk. A 900-line diff is not more
    # likely to be wrong than a 9-line one; it is more expensive to check.
    # Mixing the two makes a queue fill up with the biggest diffs, which is
    # exactly the failure the first version of this tool had (see docs/TECHNICAL.md).
    "cost_base": 1.0,
    "cost_per_line": 0.02,
    "cost_per_file": 0.2,
    # Only findings at this severity or above may move a diff up the queue.
    # Advisory rules (severity 1-3) fire on most real commits, so ordering by
    # them measurably hurt recall: see the ablation table in docs/TECHNICAL.md.
    # They still appear in the report.
    "signal_severity": 4,
}


@dataclass
class Assessment:
    name: str
    sha: str
    score: float                   # risk, 0..inf
    state: str                     # pass | review | block
    findings: list[R.Finding]
    files: int
    churn: int
    blocking_hits: list[str]
    reasons: list[str]
    paths: list[str] = field(default_factory=list)
    cost: float = 1.0              # relative review cost
    ceiling: int = 0               # worst finding severity present, 0 if none
    signal: float = 0.0            # risk from findings at severity >= 4 only

    @property
    def risk(self) -> float:
        return self.score

    @property
    def priority(self) -> float:
        """Signal risk per unit of review cost: what a limited reviewer should
        read first. Advisory findings are excluded on purpose."""
        return round(self.signal / max(self.cost, 0.1), 4)

    @property
    def rule_ids(self) -> list[str]:
        seen, out = set(), []
        for f in self.findings:
            if f.rule_id not in seen:
                seen.add(f.rule_id)
                out.append(f.rule_id)
        return out


def analyse(ds: DiffSet, name: str = "diff") -> Assessment:
    findings: list[R.Finding] = []
    for fd in ds.files:
        for f in R.check_file(fd):
            if f.rule_id == "RG010":
                continue  # evaluated at diff level, below
            findings.append(f)

    prod = [fd for fd in ds.files if P.is_production_source(fd.path) and fd.churn > 0]
    tests = [fd for fd in ds.files if P.is_test(fd.path) and fd.churn > 0]
    if prod and not tests:
        findings.append(R.Finding(
            "RG010", 3, "production change without test change", prod[0].path, None,
            "%d production file(s) changed, 0 test files" % len(prod), "verification"))

    # score: capped per-rule count * severity, plus a documented review-load prior
    per_rule: dict[str, list[R.Finding]] = {}
    for f in findings:
        per_rule.setdefault(f.rule_id, []).append(f)
    score = 0.0
    signal = 0.0
    for rid, fs in per_rule.items():
        cap = POLICY["rule_count_cap"]
        contribution = min(len(fs), cap) * max(f.severity for f in fs)
        score += contribution
        if max(f.severity for f in fs) >= POLICY["signal_severity"]:
            signal += contribution

    cost = (POLICY["cost_base"]
            + ds.churn * POLICY["cost_per_line"]
            + len(ds.files) * POLICY["cost_per_file"])

    ceiling = max((f.severity for f in findings), default=0)
    blocking = [rid for rid in per_rule if rid in POLICY["block_on_rules"]]
    if blocking or ceiling >= POLICY["block_severity"]:
        state = "block"
    elif ceiling >= POLICY["review_severity"] or score >= POLICY["review_score"]:
        state = "review"
    else:
        state = "pass"

    reasons: list[str] = []
    if ceiling >= POLICY["block_severity"] and not blocking:
        top = max(findings, key=lambda f: f.severity)
        reasons.append("%s %s (%s:%s)" % (top.rule_id, top.title, top.path, top.line or "-"))
    for rid in sorted(blocking):
        f = per_rule[rid][0]
        reasons.append("%s %s (%s:%s)" % (rid, R.RULE_BY_ID[rid].title, f.path, f.line or "-"))

    return Assessment(
        name=name, sha=ds.sha256(), score=round(score, 2), state=state,
        findings=findings, files=len(ds.files), churn=ds.churn,
        blocking_hits=sorted(blocking), reasons=reasons, paths=ds.paths,
        cost=round(cost, 3), ceiling=ceiling, signal=round(signal, 2),
    )


# ------------------------------------------------------------------ approvals

def approval_path(approvals_dir: str, sha: str) -> str:
    return os.path.join(approvals_dir, sha + ".json")


def load_approval(approvals_dir: str, sha: str) -> dict | None:
    p = approval_path(approvals_dir, sha)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return None


def write_approval(approvals_dir: str, sha: str, approver: str, note: str,
                   acknowledged: list[str]) -> str:
    os.makedirs(approvals_dir, exist_ok=True)
    rec = {
        "diff_sha256": sha,
        "approver": approver,
        "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": note,
        "acknowledged_rules": sorted(set(acknowledged)),
        "policy_version": POLICY["version"],
    }
    p = approval_path(approvals_dir, sha)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return p


def apply_approval(a: Assessment, approvals_dir: str | None) -> tuple[str, str | None]:
    """Return (final_state, note). An approval is bound to the diff hash, so any
    edit to the diff voids it and the block comes back."""
    if a.state != "block" or not approvals_dir:
        return a.state, None
    rec = load_approval(approvals_dir, a.sha)
    if not rec:
        return a.state, "no approval on record for this exact diff"
    if rec.get("diff_sha256") != a.sha:
        return a.state, "approval is for a different diff (stale)"
    ack = set(rec.get("acknowledged_rules") or [])
    missing = [r for r in a.blocking_hits if r not in ack]
    if missing:
        return a.state, "approval does not cover %s" % ", ".join(sorted(missing))
    return "block_overridden", "overridden by %s at %s" % (rec.get("approver"), rec.get("approved_at"))


EXIT_CODES = {"pass": 0, "review": 0, "block": 2, "block_overridden": 0}
