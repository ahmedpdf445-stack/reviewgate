# reviewgate: technical design and measurement

This document explains what the tool does, why each part exists, how it was
measured, and where the measurement is weak. It is written so that someone who
disagrees with a design decision can find the number behind it and re-run it.

Contents

1. Scope and non-goals
2. Pipeline
3. Rule taxonomy
4. Scoring: three separate quantities
5. Ordering policy, and two design failures it came from
6. Benchmark construction
7. Statistics
8. Results
9. Ablations, base rate, throughput
10. Threats to validity
11. What would falsify this

---

## 1. Scope and non-goals

In scope: given a queue of unified diffs and a review budget, produce an order
that puts the highest-risk work first, a per-diff state with named reasons, and
a record of what the budget did not cover.

Out of scope: reading the code for you, understanding intent, judging design,
semantic equivalence, or anything that needs the whole repository rather than a
diff. The tool never fetches, executes, or builds the code it inspects. It reads
text and returns a verdict.

## 2. Pipeline

```
unified diff text
  -> diffparse.parse()      FileDiff[] with hunks and per-line old/new numbers
  -> rules.check_file()     Finding[] per file (29 rules, isolated, exception-safe)
  -> score.analyse()        risk, cost, ceiling, signal, state, reasons
  -> triage.rank()          order + selected + deferred under a budget
  -> score.apply_approval() override bound to the diff SHA-256
```

Two properties are deliberate:

- **A rule can never take the gate down.** `check_file` wraps every rule and
  turns an exception into a severity-1 finding, so a malformed diff produces a
  noisy report, not a crashed CI job.
- **Findings always carry a location.** Even diff-level signals (a production
  change with no test change) point at a file, so a reviewer can jump to it.

## 3. Rule taxonomy

Severity is the tool's own claim about how much a human should care. Blocking
means the gate refuses the run without an explicit human acknowledgement.

| rule | sev | category | blocks | why it exists |
|---|---|---|---|---|
| RG001 | 3 | supply-chain | | A manifest changed. Context for the two below, not a finding on its own. |
| RG002 | 4 | supply-chain | yes | A dependency with no version specifier or with `*`/`latest`. Unreviewable by definition: the next install can change the code you run. |
| RG003 | 2 | supply-chain | | A lockfile changed. Usually the consequence of RG001, occasionally the only place a real change appears. |
| RG004 | 4 | security | | A change inside an auth, crypto, credential or permission path, or new auth-shaped code. This is where small diffs cause large incidents. |
| RG005 | 5 | secrets | yes | A credential literal: a live key prefix, a private key block, or a password assignment with a value. In test files only real key shapes count, because fixtures are fixtures. |
| RG006 | 5 | security | yes | An injection sink: `eval`, `exec`, `shell=True`, `pickle.loads`, `yaml.load` without a Loader, string-built SQL, `innerHTML`. Skipped in test files. |
| RG007 | 4 | reliability | | An exception whose body does nothing. The defect is not the `except`, it is the empty body, so the rule looks at the handler. |
| RG008 | 5 | verification | yes | A test file deleted. Not "tests changed", not "fewer assertions": a file of tests is gone. |
| RG009 | 4 | verification | | A test newly skipped, xfailed or `@Ignore`d. Verification that silently stopped running. |
| RG010 | 3 | verification | | Production source changed and no test file changed. A base condition, so it is reported but never allowed to move a diff up the queue. |
| RG011 | 4 | data | | A migration path or a schema statement. The class of change that is cheap to review now and expensive to review after deploy. |
| RG012 | 5 | data | yes | `DROP`, `TRUNCATE`, or `DELETE` without a `WHERE`. |
| RG013 | 5 | permissions | yes | A permission widened: `chmod 777`, `0.0.0.0/0`, CORS `*`, `privileged: true`, `verify=False`, public ACLs. Not applied to docs or test files. |
| RG014 | 4 | permissions | | Plain `http://` where it is actually used as an endpoint. A URL in a docstring is documentation, not a transport decision. |
| RG015 | 2 | hygiene | | A `print`, `console.log`, `debugger` or `pdb` left in production code. |
| RG016 | 1 | hygiene | | A new TODO or FIXME. Recorded, never ranked. |
| RG017 | 2 | capacity | | A diff of 400+ changed lines or 20+ hunks. Large diffs get less real review per line; the cost model also charges for them, which is the mechanism that matters. |
| RG018 | 3 | reliability | | A new outbound network call with no timeout in the same hunk. |
| RG019 | 3 | contract | | A public function or method signature changed. Callers outside the diff are the risk. |
| RG020 | 3 | completeness | | `NotImplementedError`, an explicit stub, or a "not implemented yet" path added. The signature of work that shipped half done. |
| RG021 | 2 | reliability | | A file opened without a context manager. |
| RG022 | 2 | capacity | | A binary or generated file changed. Unreviewable, and it still consumes budget. |
| RG023 | 3 | deployment | | CI or infrastructure changed. |
| RG024 | 3 | deployment | | A container runs privileged, on host networking, or on an unpinned `:latest` tag. |
| RG025 | 5 | permissions | yes | An authorization predicate that compared something now returns a constant. The removed line must reference a role, permission, group, tenant or scope; a refactored `is_safe()` is not a privilege escalation. |
| RG026 | 5 | permissions | yes | An exception swallowed on the auth path. Swallowing a failure during authentication turns "deny" into "allow". |
| RG027 | 4 | reliability | | A guard clause deleted with nothing equivalent added back. |
| RG028 | 3 | verification | | A test file lost lines and gained none. Advisory, because moving tests to another file is a legitimate refactor. |
| RG029 | 3 | verification | | Assertions removed. Advisory: counting assertions is a weak heuristic and it was demoted after it produced noise on real commits. |

Every rule has at least one unit test, including the negative case (the rule
must stay quiet on the benign version of the same line).

## 4. Scoring: three separate quantities

The first version of this tool had one number and it was wrong. There are three.

- **risk** (`score`): the sum over rules of `min(count, 3) * severity`. Used for
  reporting and as a tiebreaker. Advisory rules contribute, so a diff with five
  TODOs scores 5.
- **cost**: `1 + 0.02 * changed_lines + 0.2 * files`. A relative measure of what
  it costs a reviewer to look at this diff. It is a property of the diff, not of
  the person.
- **signal**: the same sum as risk, but only over findings at severity 4 or
  above. This is the number that decides queue order.

**State** is decided by the ceiling, not by the sum:

```
block  if any blocking rule fired, or the worst finding is severity 5
review if the worst finding is severity 4, or risk >= 10
pass   otherwise
```

Five advisory findings are not worse than one credential leak. Summing them
made a queue where everything was "review" and nothing was urgent.

**Priority** is `signal / cost`: expected value per unit of reviewer attention.

## 5. Ordering policy, and two design failures it came from

Ordering key: `(severity ceiling, state rank, priority, signal)`.

The two failures are worth recording because both were measured on the same
harness that now reports the fix.

### Failure 1: size folded into risk

v0.0.1 added a size term to the risk score and ordered by
`(state, score, churn)`. Effect: being large made a diff both riskier and
higher ranked, so the budget filled with the largest diffs. Replayed on corpus A
with the current rules, that ordering reviews 14 diffs out of a 440-diff queue
and catches **10 of 200 defects (5.0%)**, against arrival order's 49 (24.8%).
The first live run of that version caught 35 against arrival order's 40, which
is what started the redesign.

Fix: size left the risk score entirely and became cost.

### Failure 2: ordering by the sum

v0.0.2 ordered by `(state, score/cost)`. Two rules, RG001 (manifest changed)
and RG010 (production change without test change), fire on 198 and 173 of 240
real commits. They carry almost no information, but they add to every score, so
the queue filled with ordinary commits that happened to touch a manifest.

Fix: the severity ceiling decides order, and only severity 4+ findings enter
`signal`. Measured effect of the change, same corpus and budget: 83 defects
caught before, 110 after.

Both failures are reproducible: `python3 -m bench.harness` reports the v0.0.1
ordering next to the current one in `order_comparison`.

## 6. Benchmark construction

### Clean half

Real merged commits from `git log`, filtered to commits that a human reviewer
would actually have read: at least one non-test Python source file changed, no
bot authors (dependabot, renovate, pre-commit-ci, github-actions), no CI-only or
docs-only or dependency-bump commits, churn between 1 and 900 lines, at most 25
files. Label: `clean`, meaning "merged, and no defect was reported for it at
labelling time". That is not the same as "correct" and the README says so.

### Defective half

Real source files from the same repositories with exactly one injected defect
from `bench/mutations.py`. Twelve operators, each a defect class from ordinary
review practice:

`logic-inversion`, `boundary`, `missing-guard`, `swallowed-error`,
`hardcoded-secret`, `debug-residue`, `test-weakening`, `injection`,
`tls-bypass`, `unpinned-dependency`, `silent-null`, `authz-removal`.

The label is the injection record, so it is exact. Two constraints keep the
labels honest: a defect class is only injected into a file where that class is
meaningful (test weakening goes into test files, everything else into
production files), and the mutation is anchored on the exact original lines, so
it cannot silently fail to apply.

Corpora:

| corpus | repositories | clean | defective | total |
|---|---|---|---|---|
| A | flask, requests, django | 240 | 200 | 440 |
| B | httpx | 120 | 56 | 176 |
| C | starlette | 120 | 73 | 193 |
| D | click (built after the last code change, run once) | 120 | 69 | 189 |

### Budgets

Three ways to spend the same review capacity:

- **review lines**: a fraction of the queue's total changed lines. Models "read
  N lines today". Greedy in queue order.
- **reviewer minutes**: the effort model above. Adds a fixed cost per diff, so
  picking many tiny diffs is not free.
- **diff count**: the simplest and least realistic, reported for completeness.

## 7. Statistics

For each budget, 400 random arrival orders are drawn. Arrival order (FIFO) is
the baseline: the same queue read in the order it arrived. The gate's order is
deterministic, so its result is the same every draw and the comparison is a
paired difference.

Reported: mean defects caught, recall against the injected total, precision of
the reviewed set, and the 5th and 95th percentile of the paired difference. The
percentiles matter: at a 30% budget the gate's advantage shrinks and the 5th
percentile of the paired difference goes negative on corpus A, which means a
large enough budget makes the ordering close to irrelevant.

## 8. Results

Generated by `python3 -m bench.report_tables` from `bench/out/results-*.json`.
Numbers below are from the run recorded in this repository.

### Ordering comparison at 20% of review capacity (same budget for all three)

| corpus | arrival order (FIFO) | v0.0.1 ordering | v0.1.0 ordering |
|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 49 defects (24.8%) | 10 defects (5.0%) | 110 defects (55.0%) |
| B - held-out (httpx) | 16 defects (29.5%) | 4 defects (7.1%) | 35 defects (62.5%) |
| C - second validation (starlette) | 22 defects (30.1%) | 15 defects (20.5%) | 38 defects (52.0%) |
| D - untouched validation (click) | 23 defects (34.6%) | 16 defects (23.2%) | 41 defects (59.4%) |

### Before/after, review-line budget

| corpus | budget | FIFO caught | gate caught | lift | FIFO precision | gate precision |
|---|---|---|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 10% | 29 (15.0%) | 110 (55.0%) | +40.0 pp | 48.7% | 82.7% |
| A - tuning corpus (flask, requests, django) | 20% | 48 (24.2%) | 110 (55.0%) | +30.8 pp | 47.0% | 76.9% |
| A - tuning corpus (flask, requests, django) | 30% | 68 (34.1%) | 110 (55.0%) | +20.9 pp | 46.5% | 71.9% |
| B - held-out (httpx) | 10% | 11 (20.0%) | 35 (62.5%) | +42.5 pp | 39.5% | 76.1% |
| B - held-out (httpx) | 20% | 16 (29.6%) | 35 (62.5%) | +32.9 pp | 36.6% | 72.9% |
| B - held-out (httpx) | 30% | 22 (39.9%) | 35 (62.5%) | +22.6 pp | 35.5% | 67.3% |
| C - second validation (starlette) | 10% | 14 (20.2%) | 44 (60.3%) | +40.0 pp | 47.4% | 74.6% |
| C - second validation (starlette) | 20% | 22 (30.4%) | 45 (61.6%) | +31.2 pp | 43.9% | 71.4% |
| C - second validation (starlette) | 30% | 29 (40.1%) | 43 (58.9%) | +18.8 pp | 42.2% | 67.2% |
| D - untouched validation (click) | 10% | 16 (23.9%) | 43 (62.3%) | +38.5 pp | 50.3% | 76.8% |
| D - untouched validation (click) | 20% | 23 (33.8%) | 43 (62.3%) | +28.5 pp | 45.4% | 69.3% |
| D - untouched validation (click) | 30% | 30 (43.8%) | 43 (62.3%) | +18.5 pp | 43.0% | 61.4% |

### Before/after, reviewer-minute budget

| corpus | budget | FIFO caught | gate caught | lift | FIFO precision | gate precision |
|---|---|---|---|---|---|---|
| A - tuning corpus (flask, requests, django) | 10% | 20 (10.2%) | 46 (23.0%) | +12.8 pp | 45.6% | 90.2% |
| A - tuning corpus (flask, requests, django) | 20% | 40 (20.2%) | 106 (53.0%) | +32.8 pp | 45.6% | 95.5% |
| A - tuning corpus (flask, requests, django) | 30% | 59 (29.8%) | 110 (55.0%) | +25.2 pp | 45.2% | 80.3% |
| B - held-out (httpx) | 10% | 5 (10.6%) | 14 (25.0%) | +14.4 pp | 32.7% | 77.8% |
| B - held-out (httpx) | 20% | 11 (20.8%) | 35 (62.5%) | +41.7 pp | 32.6% | 85.4% |
| B - held-out (httpx) | 30% | 17 (31.1%) | 35 (62.5%) | +31.5 pp | 32.6% | 68.6% |
| C - second validation (starlette) | 10% | 8 (11.0%) | 26 (35.6%) | +24.6 pp | 39.9% | 96.3% |
| C - second validation (starlette) | 20% | 15 (21.0%) | 38 (52.0%) | +31.1 pp | 38.9% | 79.2% |
| C - second validation (starlette) | 30% | 22 (30.7%) | 38 (52.0%) | +21.4 pp | 38.2% | 66.7% |
| D - untouched validation (click) | 10% | 7 (11.2%) | 36 (52.2%) | +41.0 pp | 38.4% | 97.3% |
| D - untouched validation (click) | 20% | 14 (21.2%) | 40 (58.0%) | +36.8 pp | 37.6% | 76.9% |
| D - untouched validation (click) | 30% | 21 (31.2%) | 40 (58.0%) | +26.8 pp | 37.2% | 67.8% |

### Detection by injected defect class (corpus A)

| defect class | injected | flagged at severity 4+ | blocked |
|---|---|---|---|
| hardcoded_secret | 27 | 27 | 27 |
| logic_inversion | 26 | 0 | 0 |
| silent_null | 26 | 0 | 0 |
| swallowed_error | 26 | 26 | 0 |
| test_weakening | 26 | 26 | 0 |
| missing_guard | 24 | 24 | 0 |
| debug_residue | 22 | 0 | 0 |
| boundary | 18 | 2 | 0 |
| sql_injection | 2 | 2 | 2 |
| tls_bypass | 2 | 2 | 2 |
| unpinned_dependency | 1 | 1 | 1 |
| **total** | **200** | **110** | **32** |

False blocks on real merged commits: **0 of 240** (corpus A), **1 of 120** (B), **0 of 120** (C).

Classifier throughput: 0.72 ms per diff mean, 2.04 ms p95, 1,387 diffs/second (single core, corpus A). Timings are machine-dependent; the accuracy figures are not.
At a realistic 5% defect rate, precision of the reviewed set: 5.2% (FIFO) vs 13.9% (gate).


## 9. Ablations, base rate, throughput

**Ablation.** Removing RG010 from the rule set, and ordering with advisory rules
included, both leave the headline number unchanged on corpus A. The reason is
mechanical: the gate's selected set is small enough (about 140 diffs at a 20%
line budget) that all 110 detectable defects fit inside it, so ordering *within*
the selected set does not bind. Ordering only binds when the budget is tight
enough to exclude detectable defects, which is exactly the 10% column. This is
reported as a limitation of the ablation, not as evidence that the design
choices do not matter.

**Base rate.** The corpora are about 45% defective, which is nothing like real
life. Resampling to a 5% prevalence and reviewing 20% of the queue: precision
of the reviewed set is 5.2% under arrival order and 13.9% under the gate. So at
a realistic defect rate the gate is roughly 2.7 times more likely to hand a
reviewer a real defect, and still wrong about six times out of seven. A tool
that claimed more than that on this evidence would be lying.

**Throughput.** 0.72 ms per diff mean, 2.04 ms at p95, about 1,387 diffs per
second on one core in this run. Timings are machine-dependent; the cost of the
tool is not the bottleneck; the human is.

## 10. Threats to validity

Ordered by how much damage each one does.

1. **The defects are injected, not observed.** Mutation operators produce
   defects that look like defects a rule can catch. A real defect population
   contains more semantic errors, more wrong-but-plausible logic, and more
   interaction bugs, all of which are exactly the classes this tool misses. The
   55% detection ceiling is a ceiling on these 200 injected defects, not on
   reality.
2. **The clean half is labelled by absence of a report.** A merged commit with
   an unnoticed bug is labelled clean. This makes the false-block rate look
   better than it is and the precision numbers optimistic.
3. **All four corpora were inspected during development.** Rule bugs were fixed
   after looking at false blocks on A, B and C. D was built after the last code
   change and run once, which is the only genuinely untouched number here. One
   repository is a weak validation set.
4. **The corpora are Python-heavy and library-shaped.** Flask, requests, django,
   httpx, starlette and click are well-maintained libraries with small, tidy
   commits. A monorepo with 900-line commits, generated code and vendored
   dependencies would look different.
5. **The line budget favours the gate.** Injected defects average 2.6 changed
   lines; real commits average 48.5. Under a line budget the gate can review
   roughly 140 diffs where arrival order reviews 85. The minute budget was added
   specifically to remove that advantage, and the lift survives it, but the two
   budgets do not measure the same thing.
6. **The reviewer-minute model is invented.** Three minutes per diff, half a
   minute per ten lines, one minute per file. No human was timed.
7. **Greedy line selection is not monotone.** A larger line budget can produce a
   slightly different set, which is why corpus C shows 45 defects at 20% and 43
   at 30%. It is a property of greedy in-order filling, not of the ranking.
8. **One author, one implementation, no independent replication.** The rules,
   the mutations and the harness were written by the same person in the same
   week. Agreement between them is not evidence of correctness.

## 11. What would falsify this

- Running the same harness on a repository whose commit history contains known
  post-merge defects (a bug-fix commit implies the parent was defective) and
  finding that the gate's ordering does not beat arrival order there. That
  experiment needs no mutation operators and is the obvious next step.
- A team that adopts the gate and shows no change in time-to-detect on their own
  queue.
- Showing that the defects the gate catches are the ones a reviewer would have
  found anyway in the first five minutes. The current harness cannot distinguish
  those.

Until one of those runs, the honest claim is: on four public Python
repositories, with injected defects of eleven classes, ranking by severity and
risk-per-cost put about 30 percentage points more defects in front of a reviewer
at the same budget than reading the queue in arrival order, and it still cannot
see about half of them.
