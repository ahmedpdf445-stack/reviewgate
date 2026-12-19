"""Queue triage under a review budget.

The system does not review code. It decides what a human must read first, and
it keeps an explicit record of what the budget did not cover, so "nobody looked
at this" is a stated fact rather than an accident.
"""
from __future__ import annotations

from dataclasses import dataclass

from .score import Assessment, POLICY

# Documented effort model. This is an assumption, not a measurement: the tool
# cannot know how long a human takes. It is configurable and it is reported as
# an assumption wherever minutes are used.
DEFAULT_MODEL = {
    "base_minutes": 3.0,
    "minutes_per_10_lines": 0.5,
    "minutes_per_file": 1.0,
    "state_penalty": {"pass": 0.0, "review": 1.0, "block": 2.0},
}


def effort_minutes(a: Assessment, model: dict | None = None) -> float:
    m = model or DEFAULT_MODEL
    lines = a.churn
    return round(m["base_minutes"]
                 + (lines / 10.0) * m["minutes_per_10_lines"]
                 + a.files * m["minutes_per_file"]
                 + m["state_penalty"].get(a.state, 0.0), 2)


STATE_RANK = {"block": 3, "review": 2, "pass": 1}


def _key(a: Assessment):
    """Worst finding first, then state, then risk per unit of review cost.

    Ordering by the severity ceiling rather than by the summed score is what
    stops a queue filling with large diffs that trip three advisory rules while
    a four-line credential leak waits behind them. The first version ordered by
    summed score and did measurably worse than arrival order; docs/TECHNICAL.md
    has those numbers.
    """
    return (a.ceiling, STATE_RANK.get(a.state, 0), a.priority, a.signal)


@dataclass
class TriageResult:
    order: list[Assessment]
    selected: list[Assessment]
    deferred: list[Assessment]
    budget: dict
    strategy: str

    def summary(self) -> dict:
        return {
            "strategy": self.strategy,
            "budget": self.budget,
            "queue": len(self.order),
            "selected": len(self.selected),
            "deferred": len(self.deferred),
            "selected_churn": sum(a.churn for a in self.selected),
            "deferred_churn": sum(a.churn for a in self.deferred),
            "selected_blocking": sum(1 for a in self.selected if a.state == "block"),
            "deferred_blocking": sum(1 for a in self.deferred if a.state == "block"),
        }


def rank(items: list[Assessment], strategy: str = "risk", budget_count: int | None = None,
         budget_minutes: float | None = None, model: dict | None = None) -> TriageResult:
    if strategy == "fifo":
        order = list(items)  # caller supplies arrival order
    elif strategy == "risk":
        order = sorted(items, key=_key, reverse=True)
    elif strategy in ("risk_per_minute", "priority"):
        order = sorted(items, key=_key, reverse=True)
    else:
        raise ValueError("unknown strategy: %s" % strategy)

    if budget_count is not None:
        selected = order[:max(0, budget_count)]
        deferred = order[max(0, budget_count):]
    elif budget_minutes is not None:
        selected, spent = [], 0.0
        deferred = []
        for a in order:
            cost = effort_minutes(a, model)
            if spent + cost <= budget_minutes:
                selected.append(a)
                spent += cost
            else:
                deferred.append(a)
    else:
        selected, deferred = list(order), []

    return TriageResult(order=order, selected=selected, deferred=deferred,
                        budget={"count": budget_count, "minutes": budget_minutes},
                        strategy=strategy)


def coverage_gap(res: TriageResult) -> dict:
    """What the budget left unread, stated plainly."""
    return {
        "deferred_total": len(res.deferred),
        "deferred_block_state": [a.name for a in res.deferred if a.state == "block"],
        "deferred_review_state": [a.name for a in res.deferred if a.state == "review"],
        "deferred_lines": sum(a.churn for a in res.deferred),
    }
