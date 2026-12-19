"""Build a labelled diff corpus from a real repository.

Two halves:
  clean     - real commits from the repository's own history, taken verbatim
              from `git show`. Labelled "no known defect", which is not the
              same as "no defect": the write-up says so.
  defective - real files from the repository with one injected defect each,
              produced by bench/mutations.py. The label comes from the
              injection record, so it is exact.

Usage:
  python3 -m bench.build_bench --repo ~/src/flask --out bench/corpus \
      --clean 120 --mutants 120 --seed 7
"""
from __future__ import annotations

import argparse
import difflib
import re
import json
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bench.mutations import OPERATORS, apply_mutation  # noqa: E402

SKIP_DIRS = ("docs/", "examples/", "CHANGES", ".github/", "tests/typing/")
SOURCE_HINT = ("/src/", "src/", "lib/")


def git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True).stdout


BOT_RE = re.compile(r"(?i)(\[bot\]|dependabot|renovate|pre-commit-ci|github-actions|autofix)")


def collect_clean(repo, limit, rng):
    """Real merged commits that a human reviewer would actually have read:
    at least one non-test source file changed, no bot authors, no CI-only or
    docs-only or dependency-bump commits. Filtering is documented in the README
    because it changes what the corpus represents."""
    shas = [s for s in git(repo, "log", "--no-merges", "--pretty=%H", "-n", "2000").split() if s]
    out = []
    for sha in shas:
        author = git(repo, "log", "-1", "--pretty=%an", sha).strip()
        if BOT_RE.search(author):
            continue
        stat = git(repo, "show", "--format=", "--numstat", sha)
        files = [ln.split("\t") for ln in stat.strip().split("\n") if ln.strip()]
        if not files:
            continue
        churn = sum(int(f[0]) + int(f[1]) for f in files if f[0].isdigit() and f[1].isdigit())
        if churn == 0 or churn > 900:
            continue
        if len(files) > 25:
            continue
        patch = git(repo, "show", "--format=", "--patch", "--no-color", sha)
        if not patch.strip() or "Binary files" in patch:
            continue
        source_files = [f[2] for f in files if len(f) > 2 and f[2].endswith(".py")
                        and "/tests/" not in f[2] and not f[2].startswith("tests/")
                        and not f[2].startswith("docs/")]
        if not source_files:
            continue
        out.append({"name": "clean-%s" % sha[:10], "label": "clean", "defect_class": None,
                    "diff": patch, "sha": sha, "churn": churn, "files": len(files),
                    "subject": git(repo, "log", "-1", "--pretty=%s", sha).strip()})
        if len(out) >= limit:
            break
    rng.shuffle(out)
    return out[:limit]


def list_files(repo):
    out = []
    for root, dirs, names in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "docs", "examples", "__pycache__")]
        for n in names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, repo)
            if any(rel.startswith(s) for s in SKIP_DIRS):
                continue
            if not (n.endswith(".py") or n.endswith(".txt")):
                continue
            if os.path.getsize(p) > 200_000:
                continue
            out.append(rel)
    return sorted(out)


def build_mutants(repo, target, per_op, rng):
    # repo: source tree to mutate (may be a separate checkout from the history repo)
    files = list_files(repo)
    is_test_path = lambda p: ("/test" in p or p.startswith("test") or "/tests/" in p)
    by_op = {name: [] for name, _, _ in OPERATORS}
    for rel in files:
        path = os.path.join(repo, rel)
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        lines = text.split("\n")
        if len(lines) < 6:
            continue
        for name, fn, exts in OPERATORS:
            if not any(rel.endswith(e) for e in exts):
                continue
            # a defect class placed in the wrong file type is not an instance of
            # that class: debug residue in a test file is not production residue
            if name == "test_weakening" and not is_test_path(rel):
                continue
            if name != "test_weakening" and is_test_path(rel):
                continue
            try:
                cands = fn(lines, rel)
            except Exception:
                continue
            if not cands:
                continue
            mut = rng.choice(cands)
            try:
                mutated = apply_mutation(lines, mut)
            except ValueError:
                continue
            new_text = "\n".join(mutated)
            if new_text == text:
                continue
            patch = "".join(difflib.unified_diff(
                text.splitlines(True), new_text.splitlines(True),
                fromfile="a/" + rel, tofile="b/" + rel, n=3))
            if not patch.strip():
                continue
            patch = "diff --git a/%s b/%s\n" % (rel, rel) + patch
            by_op[name].append({
                "name": "mut-%s-%s-%s" % (os.path.basename(repo).replace(".", ""), name.replace("_", ""), rel.replace("/", "_")),
                "label": "defective", "defect_class": name, "path": rel,
                "line": mut.line_no, "description": mut.description,
                "diff": patch, "churn": sum(1 for l in patch.split("\n") if l[:1] in "+-" and not l.startswith(("+++", "---"))),
                "files": 1, "subject": mut.description,
            })
    out = []
    for name in by_op:
        rng.shuffle(by_op[name])
        out.extend(by_op[name][:per_op])
    rng.shuffle(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", action="append", required=True)
    ap.add_argument("--out", default="bench/corpus")
    ap.add_argument("--clean", type=int, default=120)
    ap.add_argument("--mutants", type=int, default=120)
    ap.add_argument("--per-op", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    clean, mutants = [], []
    with_hist = [r for r in args.repo if len(git(r, "log", "--no-merges", "--pretty=%H", "-n", "10").split()) > 5]
    per = max(1, -(-args.clean // max(1, len(with_hist))))
    for repo in args.repo:
        if repo in with_hist:
            clean.extend(collect_clean(repo, per, rng))
        mutants.extend(build_mutants(repo, args.out, args.per_op, rng))
        print("  %-40s clean=%d mutants=%d" % (os.path.basename(repo),
              len([c for c in clean if c.get("sha")]), len(mutants)))
    if len(mutants) > args.mutants:
        # keep class balance
        buckets = {}
        for m in mutants:
            buckets.setdefault(m["defect_class"], []).append(m)
        keep, i = [], 0
        while len(keep) < args.mutants:
            added = False
            for cls in sorted(buckets):
                if i < len(buckets[cls]) and len(keep) < args.mutants:
                    keep.append(buckets[cls][i])
                    added = True
            if not added:
                break
            i += 1
        mutants = keep

    os.makedirs(os.path.join(args.out, "queue"), exist_ok=True)
    labels = []
    for item in clean + mutants:
        fn = os.path.join(args.out, "queue", item["name"] + ".diff")
        with open(fn, "w", encoding="utf-8") as fh:
            fh.write(item["diff"])
        labels.append({k: item[k] for k in ("name", "label", "defect_class", "subject", "churn", "files")}
                      | ({"path": item["path"], "line": item["line"], "description": item["description"]}
                         if item["label"] == "defective" else {}))
    with open(os.path.join(args.out, "labels.json"), "w", encoding="utf-8") as fh:
        json.dump({"repos": [os.path.abspath(r) for r in args.repo], "seed": args.seed,
                   "clean": len(clean), "defective": len(mutants), "items": labels}, fh, indent=1)

    clean = clean[:args.clean]
    print("clean: %d   defective: %d   total: %d" % (len(clean), len(mutants), len(clean) + len(mutants)))
    from collections import Counter
    print("classes:", dict(Counter(m["defect_class"] for m in mutants)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
