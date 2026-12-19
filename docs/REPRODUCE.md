# Reproducing the numbers

Everything below runs on a laptop with Python 3.9 or newer. No dependencies, no
API keys, no network unless you rebuild the corpora from source.

## One command

```bash
git clone <repo> reviewgate && cd reviewgate
tar -xzf bench/corpus-queues.tar.gz
bash run_all.sh
```

The archive restores all 998 diff files to the four queue directories, with the
original paths preserved. Run the extraction command from the repository root
before `bash run_all.sh`.

That runs 56 unit tests, the harness on the four committed corpora (400 random
arrival orders per cell), regenerates `bench/out/tables.md` and rewrites
`docs/CASE-STUDY.md` from the corpus files. About 15 seconds on one core.

## What you should see

```
== unit tests ==
Ran 56 tests in 0.006s
OK
== harness ==
== tables and case study ==
wrote docs/CASE-STUDY.md
done. see bench/out/tables.md
```

`bench/out/results-A.json` should contain, at the 20% line budget:

```
"fifo_mean_caught": 48.31, "gate_mean_caught": 110, "recall_lift_pp": 30.8
```

Small differences in the second decimal are possible if the corpus is rebuilt
with a different `--seed`; the committed corpora are fixed, so a plain
`bash run_all.sh` reproduces these numbers exactly.

## Step by step

```bash
python3 -m unittest discover -s tests -t . -q          # 56 tests

python3 -m reviewgate rules                            # the rule table
python3 -m reviewgate gate examples/blocked-secret.diff       # exit 2
python3 -m reviewgate gate examples/blocked-auth-bypass.diff  # exit 2
python3 -m reviewgate gate examples/clean-docs.diff           # exit 0
python3 -m reviewgate triage examples/ --budget-count 2

python3 -m bench.harness --corpus bench/corpus --out bench/out --mode lines --tag A
python3 -m bench.report_tables
```

## Rebuilding the corpora from source

Needs network access and about 350 MB of clones.

```bash
bash run_all.sh --rebuild
```

The builder clones six repositories, takes real merged commits as the clean
half, and injects one defect per mutant from real source files as the defective
half. Pinned inputs are in `bench/PROVENANCE.md`; the seed for each corpus is in
`run_all.sh` and in each `labels.json`.

## The override path

```bash
python3 -m reviewgate approve examples/blocked-secret.diff \
    --approver "a.human" --note "rotating key, ticket OPS-431"
python3 -m reviewgate gate examples/blocked-secret.diff --approvals .reviewgate/approvals
# state: BLOCK_OVERRIDDEN, exit 0

# now change one byte of the diff and the approval is void:
python3 -m reviewgate gate examples/blocked-auth-bypass.diff --approvals .reviewgate/approvals
# state: BLOCK, exit 2
```

## Timing

| step | time |
|---|---|
| unit tests | < 0.1 s |
| harness, one corpus, 400 permutations | 1 to 6 s |
| harness, all four corpora, two budget modes | about 11 s |
| corpus rebuild from clones | 40 to 90 s, mostly cloning |
