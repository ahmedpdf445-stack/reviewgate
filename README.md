# reviewgate

Review-capacity triage for code that lands faster than it can be read.

ZARVADON. Apache-2.0. Python 3.9 or newer, no dependencies, no network calls.

`reviewgate` does not review code. It decides what a human should read first when
there is more to read than there is time, refuses a change with a named reason
when it finds something that should not merge, and keeps a record of what the
budget did not cover.

---

## The problem

Review is the step that did not get faster. Generation did.

Two threads from the week this was built describe the same thing from different
sides, and both are still live (fetched 19 December 2026):

- r/devops, "Juniors are not learning anything anymore". A team lead describes
  juniors pasting model output into review threads, and answering his review
  questions by asking the model again. The PRs arrive, the review happens, and
  the understanding the review was supposed to build does not.
- r/ExperiencedDevs, "NextGen SWE is depressing" (460 comments). The argument is
  not about correctness but about capacity: the culture of reading and arguing
  about code is being replaced by producing more of it.

Links are in [docs/CASE-STUDY.md](docs/CASE-STUDY.md#context).

The measurable version of that, which is what this repository is about: a review
queue is finite and a reviewer's day is finite. In the benchmark built here, 240
real merged commits from three open-source repositories contain 11,649 changed
lines. A reviewer who reads 20% of that queue in arrival order finds 24.8% of
the injected defects. That is the number this tool moves.

## What it does

```
$ reviewgate triage queue/ --budget-count 40
```

1. **Parses** a unified diff into files, hunks and lines.
2. **Runs 29 rules** over it, each a named detector with a severity and a
   taxonomy category (secrets, injection, permissions, verification, data,
   supply chain, reliability, contract, deployment, hygiene, capacity).
3. **Decides a state** from the worst thing it found, not from a sum:
   `pass`, `review`, or `block`. Blocking rules are listed explicitly in
   `reviewgate/score.py`; the policy is data, not buried logic.
4. **Orders the queue** by severity ceiling, then by risk per unit of review
   cost. Advisory findings never move a diff ahead of a real one.
5. **Records the gap**: every diff the budget did not cover is listed as
   deferred, with its state and size. "Nobody read this" becomes a fact on the
   record instead of an assumption.
6. **Accepts an override** bound to the diff's SHA-256. A human can acknowledge
   a block; editing the diff voids the approval and the block returns.

## Results

Four corpora. A is the tuning set, B and C were used for diagnosis, D was built
after the last code change and run once. Each corpus is real merged commits from
a real repository plus real source files with one injected defect each.

At 20% of the review-line budget, same budget for both sides, 400 random arrival
orders per cell:

| corpus | arrival order | reviewgate | lift |
|---|---|---|---|
| A: flask, requests, django (240 commits, 200 defects) | 48 defects (24.2%) | 110 (55.0%) | +30.8 pp |
| B: httpx (120 commits, 56 defects) | 16 (29.6%) | 35 (62.5%) | +32.9 pp |
| C: starlette (120 commits, 73 defects) | 22 (30.4%) | 45 (61.6%) | +31.2 pp |
| D: click, untouched (120 commits, 69 defects) | 23 (33.8%) | 43 (62.3%) | +28.5 pp |

The same comparison on a reviewer-minute budget, which charges three minutes per
diff regardless of size and so removes the advantage of picking small diffs:

| corpus | arrival order | reviewgate | lift |
|---|---|---|---|
| A | 40 defects (20.2%) | 106 (53.0%) | +32.8 pp |
| B | 11 (20.8%) | 35 (62.5%) | +41.7 pp |
| C | 15 (21.0%) | 38 (52.0%) | +31.1 pp |
| D | 14 (21.2%) | 40 (58.0%) | +36.8 pp |

Full tables, per-class detection, ablations and the base-rate experiment are in
[docs/TECHNICAL.md](docs/TECHNICAL.md), generated from the harness output by
`python3 -m bench.report_tables`.

False blocks on real merged commits: **0 of 240** (A), **1 of 120** (B),
**0 of 120** (C), **0 of 120** (D). The one in B is a real test-file deletion
and is walked through in the case study.

Classifier throughput: 0.72 ms per diff mean, 2.04 ms p95, 1,387 diffs/second (single core, corpus A). Timings are machine-dependent; the accuracy figures are not.
diffs per second on one core.

## What it does not claim

- **It does not find most bugs.** Of 200 injected defects, it flagged 110 at
  severity 4 or above (55%). The other 90 were invisible to it: inverted
  conditions (0 of 26 caught), values silently replaced with `None` (0 of 26),
  boundary errors (2 of 18). No amount of ranking fixes a detector that cannot
  see the defect. This is a triage tool, not a reviewer.
- **The corpora are synthetic in one half.** The defects are injected by
  `bench/mutations.py`, so the labels are exact but the defects are of the
  classes the mutation operators produce. Real defect populations look
  different, and the write-up says so in more detail than this paragraph.
- **The "no known defect" label on clean commits is not a proof of correctness.**
  It means the commit was merged and no defect was reported for it at labelling
  time.
- **The reviewer-minute model is an assumption** (three minutes per diff, half a
  minute per ten changed lines, one minute per file). It is configurable and
  every table that uses it says so.
- **Nothing here is measured on a team.** There is no user study, no testimonial
  and no claim about what a specific company saw. It is a benchmark on public
  repositories, run by the person who wrote the rules, which is the weakest part
  of the evidence and is stated as such.

## Quick start

```bash
git clone <repo> && cd reviewgate
python3 -m reviewgate rules                       # 29 rules and their severities
python3 -m reviewgate gate examples/blocked-secret.diff        # exit 2, named reason
python3 -m reviewgate gate examples/clean-docs.diff            # exit 0
python3 -m reviewgate triage examples/ --budget-count 2        # ordered queue
python3 -m reviewgate approve examples/blocked-secret.diff \
    --approver "a.human" --note "rotating key, ticket OPS-431"
python3 -m reviewgate gate examples/blocked-secret.diff --approvals .reviewgate/approvals
```

Wire it into CI as a pre-merge step: `reviewgate gate` exits 0 for `pass` and
`review`, and 2 for `block`. A `review` state is advisory on purpose; making it
exit non-zero turns the gate into a wall and people route around walls.

## Reproduce

The 998 benchmark diffs are kept in `bench/corpus-queues.tar.gz` to make the
repository upload practical. From the repository root, restore the four queue
directories, then run the tests and benchmark:

```bash
tar -xzf bench/corpus-queues.tar.gz
bash run_all.sh          # tests, harness on four corpora, tables; about 15 s
```

or step by step in [docs/REPRODUCE.md](docs/REPRODUCE.md). The full run takes about 15 seconds. The corpora are built
from clones of flask, requests, django, httpx, starlette and click at pinned
commit hashes recorded in `bench/corpus*/labels.json`.

## Layout

```
reviewgate/         the library: diffparse, paths, rules, score, triage, report, cli
tests/              56 unit tests, stdlib unittest only
bench/              mutation operators, corpus builder, harness, table generator
examples/           three small diffs used by the quick start
docs/               TECHNICAL.md, CASE-STUDY.md, REPRODUCE.md, PUBLISH.md
```

## License

Apache-2.0, see LICENSE. Built by ZARVADON.
