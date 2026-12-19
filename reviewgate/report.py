"""Rendering: markdown and json."""
from __future__ import annotations

import json

from .score import Assessment
from .triage import TriageResult, effort_minutes, coverage_gap


def assessment_md(a: Assessment) -> str:
    lines = [
        "### %s" % a.name,
        "",
        "- state: **%s**  score: %.2f  files: %d  changed lines: %d" % (a.state, a.score, a.files, a.churn),
        "- diff sha256: `%s`" % a.sha,
    ]
    if a.reasons:
        lines.append("- reasons:")
        for r in a.reasons:
            lines.append("  - %s" % r)
    if a.findings:
        lines += ["", "| rule | sev | where | finding |", "|---|---|---|---|"]
        for f in a.findings:
            where = "%s:%s" % (f.path, f.line if f.line else "-")
            ev = f.evidence.replace("|", "\\|")
            lines.append("| %s | %d | `%s` | %s |" % (f.rule_id, f.severity, where, ev[:120]))
    else:
        lines += ["", "No rule fired."]
    return "\n".join(lines)


def assessment_json(a: Assessment) -> dict:
    return {
        "name": a.name, "sha": a.sha, "state": a.state, "score": a.score,
        "files": a.files, "churn": a.churn, "blocking": a.blocking_hits,
        "reasons": a.reasons,
        "findings": [{"rule": f.rule_id, "severity": f.severity, "category": f.category,
                      "path": f.path, "line": f.line, "evidence": f.evidence} for f in a.findings],
    }


def triage_md(res: TriageResult, model=None) -> str:
    s = res.summary()
    out = [
        "## Review queue",
        "",
        "| | |",
        "|---|---|",
        "| queue | %d diffs, %d changed lines |" % (s["queue"], sum(a.churn for a in res.order)),
        "| budget | %s |" % (("count=%s" % s["budget"]["count"]) if s["budget"]["count"] is not None
                             else ("minutes=%s" % s["budget"]["minutes"])),
        "| strategy | %s |" % s["strategy"],
        "| selected | %d diffs (%d lines), %d blocking |" % (s["selected"], s["selected_churn"], s["selected_blocking"]),
        "| deferred | %d diffs (%d lines), %d blocking |" % (s["deferred"], s["deferred_churn"], s["deferred_blocking"]),
        "",
        "### Read first",
        "",
        "| # | diff | state | score | lines | est. min | top reason |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, a in enumerate(res.selected, 1):
        out.append("| %d | %s | %s | %.1f | %d | %.1f | %s |" % (
            i, a.name, a.state, a.score, a.churn, effort_minutes(a, model),
            (a.reasons[0] if a.reasons else "-")[:90]))
    if res.deferred:
        out += ["", "### Not reviewed by this budget (recorded, not hidden)", ""]
        for a in res.deferred[:40]:
            out.append("- %s - state %s, score %.1f, %d lines" % (a.name, a.state, a.score, a.churn))
        if len(res.deferred) > 40:
            out.append("- ... and %d more" % (len(res.deferred) - 40))
    g = coverage_gap(res)
    out += ["", "Deferred lines: %d. Deferred in block state: %d." % (g["deferred_lines"], len(g["deferred_block_state"]))]
    return "\n".join(out)


def triage_json(res: TriageResult, model=None) -> dict:
    return {
        "summary": res.summary(),
        "selected": [dict(assessment_json(a), effort_minutes=effort_minutes(a, model)) for a in res.selected],
        "deferred": [dict(assessment_json(a), effort_minutes=effort_minutes(a, model)) for a in res.deferred],
        "coverage_gap": coverage_gap(res),
    }
