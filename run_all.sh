#!/usr/bin/env bash
# One command: tests, harness on the four committed corpora, regenerated tables.
# Rebuild the corpora from source clones with:  bash run_all.sh --rebuild
set -euo pipefail
cd "$(dirname "$0")"

echo "== unit tests =="
python3 -m unittest discover -s tests -t . -q

if [ "${1:-}" = "--rebuild" ]; then
  echo "== rebuilding corpora from clones (needs network) =="
  mkdir -p bench/clones && cd bench/clones
  [ -d flask ]     || git clone --depth 800 --quiet https://github.com/pallets/flask.git flask
  [ -d requests ]  || git clone --depth 500 --quiet https://github.com/psf/requests.git requests
  [ -d django ]    || git clone --depth 1   --quiet https://github.com/django/django.git django
  [ -d httpx ]     || git clone --depth 400 --quiet https://github.com/encode/httpx.git httpx
  [ -d starlette ] || git clone --depth 400 --quiet https://github.com/encode/starlette.git starlette
  [ -d click ]     || git clone --depth 300 --quiet https://github.com/pallets/click.git click
  cd ../..
  python3 -m bench.build_bench --repo bench/clones/flask --repo bench/clones/requests \
      --repo bench/clones/django --out bench/corpus --clean 240 --mutants 200 --per-op 14 --seed 7
  python3 -m bench.build_bench --repo bench/clones/httpx     --out bench/corpus-heldout  --clean 120 --mutants 100 --per-op 10 --seed 31
  python3 -m bench.build_bench --repo bench/clones/starlette --out bench/corpus-validate --clean 120 --mutants 100 --per-op 10 --seed 53
  python3 -m bench.build_bench --repo bench/clones/click     --out bench/corpus-D        --clean 120 --mutants 100 --per-op 10 --seed 97
fi

echo "== harness =="
for pair in "corpus:A" "corpus-heldout:B" "corpus-validate:C" "corpus-D:D"; do
  c=${pair%%:*}; t=${pair##*:}
  python3 -m bench.harness --corpus "bench/$c" --out bench/out --permutations 400 --mode lines   --tag "$t"  > /dev/null
  python3 -m bench.harness --corpus "bench/$c" --out bench/out --permutations 400 --mode minutes --tag "M$t" > /dev/null
done

echo "== tables and case study =="
python3 -m bench.report_tables > /dev/null
python3 -m bench.write_case_study
echo "done. see bench/out/tables.md"
