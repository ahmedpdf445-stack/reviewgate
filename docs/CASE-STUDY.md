# Case study: what a review queue looks like when nothing orders it

Three cases, all from the runs recorded in this repository: one design that
failed, one real commit the gate was right to flag, and one class of defect
the gate cannot see at all.

## Context

The problem this tool exists for is capacity, not correctness. Two threads
from the week it was built, both still live when fetched on 19 December 2026:

- [r/devops, "Juniors are not learning anything anymore"](https://www.reddit.com/r/devops/comments/1ykkkrp/juniors_are_not_learning_anything_anymore/).
  A team lead describes juniors pasting generated answers into review threads
  and answering review questions by asking the model again. The review
  happens; the understanding it was supposed to produce does not.
- [r/ExperiencedDevs, "NextGen SWE is depressing"](https://www.reddit.com/r/ExperiencedDevs/comments/1ym18r1/nextgen_swe_is_depressing/),
  460 comments. The complaint is about what is lost when producing code
  outruns reading it.

Neither thread is evidence that a tool fixes anything. They are evidence
that reviewers describe the same pressure from different desks. The rest of
this document is measurement.

---

## Case 1: the first design was worse than doing nothing

v0.0.1 of this tool scored a diff by summing rule severities and adding a
term for size, then sorted the queue by that score. It was written, tested,
and it felt right. Then the harness ran it against arrival order on the same
440-diff queue with the same budget:

| ordering | defects caught at 20% of review lines | recall |
|---|---|---|
| arrival order (read what arrives) | 49 of 200 | 24.8% |
| v0.0.1 (summed risk, size in the score) | 10 of 200 | 5.0% |
| v0.1.0 (severity ceiling, risk per cost) | 110 of 200 | 55.0% |

The first version was five times worse than doing nothing. The mechanism is
not subtle once you look: size was in the risk score, so the largest diff in
the queue was also the highest ranked. A 2,394-line budget got spent on 14
diffs, all of them large, all of them ordinary, while four-line credential
leaks waited behind them.

The fix was to separate the two quantities. Size is not risk; size is cost.
Risk is what the rules found. Order is risk per unit of cost. That is the
whole change, and it moved recall from 5.0% to 55.0% on the same corpus.

This is the part of the project worth publishing: the tool was measurably
bad, the harness said so, and the fix is in the repository with both numbers
reproducible by one command (`order_comparison` in `bench/out/results-A.json`).

---

## Case 2: a real commit, from input to verdict to override

The held-out corpus (httpx, 176 diffs) contains a real merged commit that the
gate blocks. Not an injected defect: an actual commit from the project's
history.

**The commit.** `f1157dbc4102ac8e227a0a0bb12a877f592eff58`, "Use standard
logging style (#2547)", 20 March 2023. It moves HTTPX from its own
`HTTPX_LOG_LEVEL` environment variable to the standard `logging` module,
rewrites `tests/test_utils.py`, drops the docs page for the old variable, and
deletes `tests/utils.py`, a 21-line helper whose only job was to set that
variable during tests.

**What the gate saw.** One file in the diff is a deleted test file:

```diff
diff --git a/tests/utils.py b/tests/utils.py
deleted file mode 100644
index 96bd05d..0000000
--- a/tests/utils.py
+++ /dev/null
@@ -1,21 +0,0 @@
-import contextlib
-import logging
-import os
-import typing
-
-from httpx import _utils
-
-
-@contextlib.contextmanager
-def override_log_level(log_level: str) -> typing.Iterator[None]:
```

**The verdict.**

```
state: BLOCK   score: 14.00   ceiling: 5
reason: RG008 test file deleted (tests/utils.py)
```

In the gate's queue this commit sits at position 11 of 176. In a random
arrival order its expected position is the middle of the queue, around 88.
So the gate does the one thing it is for: it puts a change that removes test
code in front of a human before the merge, instead of leaving it to chance.

**Was it right?** Half right, and the half matters. Deleting `tests/utils.py`
is a real event worth a human's eyes. It is also, in this commit, benign:
the tests that used the helper were rewritten in the same diff, and the
helper's reason to exist was removed with the variable it set. A reviewer
who opens the block sees that in about fifteen seconds.

**The override.** A block is not a wall. A human records an approval bound
to the diff's SHA-256:

```bash
reviewgate approve queue/clean-f1157dbc41.diff \
    --approver reviewer --note "helper removed with the env var; tests rewritten in the same commit"
```

The next run of `reviewgate gate` on that diff returns `block_overridden` and
exit 0. Any edit to the diff changes its hash, the approval no longer
matches, and the block returns. That is the whole design: the tool can stop a
merge, only a person can say it is fine, and that person's name is on it.

---

## Case 3: three real commits the gate was wrong about

Every rule was written before the corpora existed, and three of them were
wrong in ways only real commits exposed. They stay in the record because a
tool that reports only its hits is a brochure.

**A test fixture that looked like a leaked key.** httpx commit `99cba6ac64`,
"Fix RFC 2069 mode digest authentication", contains a digest-auth call in a
test with `username="Mufasa"` and a quoted password. The credential rule
blocked it. Fixed: in test files only real credential shapes count (live key
prefixes, private key blocks), because a fixture is a fixture. A live key in
a test is still flagged.

**An extras key that looked like a dependency.** flask commit `8bce583b95`
adds `socks` and `use_chardet_on_py3` to `setup.cfg`. Those are extras names,
not dependencies, and the unpinned-dependency rule blocked the commit over
them. Fixed: bare names only count in requirements-style `.txt` files.

**A variable name that looked like a permission.** starlette commit
`699dae42f5` touches the CORS middleware and reads `self.allow_all_origins`
inside a condition. The permission rule matched the token `allow_all` and
blocked a commit that was tightening CORS. Fixed: the rule matches
`allow_all = True` and real `*` origin patterns, not a variable named after
one.

After those fixes the false-block count on real merged commits is 0 of 240
(A), 1 of 120 (B), 0 of 120 (C), 0 of 120 (D). That number is also the
weakest evidence in the project, because all four corpora were inspected
during development; only D was built after the last code change.

---

## Case 4: the defect the gate cannot see

This is the half of the benchmark that matters more than the wins.

One injected defect in corpus A inverts a condition in real code. Here is the
whole diff:

```diff
diff --git a/src/flask/blueprints.py b/src/flask/blueprints.py
--- a/src/flask/blueprints.py
+++ b/src/flask/blueprints.py
@@ -71,7 +71,7 @@
         """
         value = current_app.config["SEND_FILE_MAX_AGE_DEFAULT"]
 
-        if value is None:
+        if not (value is None):
             return None
 
         if isinstance(value, timedelta):

```

The gate's verdict on it:

```
state: PASS
findings: RG010 (production change without test change)
# RG010 is the structural 'production change, no test change' signal,
# not a detection of the defect itself.
```

It sees nothing, because there is nothing at the diff level to see. A
negation added to a condition is one character, in a line that looks exactly
like the line it replaced. Across the 200 injected defects the pattern
repeats: inverted conditions 0 of 26 caught, values silently replaced with
`None` 0 of 26, boundary errors 2 of 18. The tool flags 110 of 200, and it
cannot be improved to catch the other 90 by better ranking, because ranking
only reorders what a detector already found.

What would take a different kind of tool: a test that fails, a property that
breaks, a reviewer who reads. `reviewgate` is the thing that decides who
reads what, not the thing that reads.

---

## What the four corpora say

| corpus | queue | arrival order, 20% budget | reviewgate, 20% budget |
|---|---|---|---|
| A: flask, requests, django | 440 | 48 (24.2%) | 110 (55.0%) |
| B: httpx | 176 | 16 (29.6%) | 35 (62.5%) |
| C: starlette | 193 | 22 (30.4%) | 45 (61.6%) |
| D: click (untouched) | 189 | 23 (33.8%) | 43 (62.3%) |

A median detectable defect sits at position 22 of 176 in the gate's queue on
corpus B, against 88 in a random arrival order. That is the entire product:
the same reviewer, the same hours, a different order.

What it is not: a reviewer. About 45% of the injected defects are invisible
to it, at a realistic defect rate the top of its queue is right about 14% of
the time, and none of this has been run on a real team's queue yet.

