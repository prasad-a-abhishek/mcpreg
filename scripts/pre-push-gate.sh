#!/usr/bin/env bash
# mcpreg pre-push quality gate (Invariant 23).
#
# Refuses `git push` unless:
#   1. README.md, LICENSE, benchmarks/BENCHMARK.md, QA_REPORT.md exist
#   2. QA_REPORT.md ends with "VERDICT: SHIP"
#   3. The full pytest suite is green (exit 0, no failures)
#   4. The benchmark script runs and writes benchmarks/BENCHMARK.md
#   5. The secret scan is clean
#
# Install: `ln -sf ../../scripts/pre-push-gate.sh .git/hooks/pre-push`
# (the repo-factory root .pre-push-gate.sh is the standard one; this is
#  a self-contained copy for this repo.)

set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

fail=0

echo "[gate] Checking required artifacts..."

required=(README.md LICENSE benchmarks/BENCHMARK.md QA_REPORT.md)
for f in "${required[@]}"; do
    if [[ ! -f "$f" ]]; then
        echo "  ✗ missing: $f"
        fail=1
    else
        echo "  ✓ $f"
    fi
done

if [[ $fail -ne 0 ]]; then
    echo "[gate] FAIL — required artifacts missing. Refusing push."
    exit 1
fi

echo "[gate] Checking QA verdict..."
if ! grep -q "^## VERDICT: SHIP" QA_REPORT.md; then
    echo "  ✗ QA_REPORT.md missing 'VERDICT: SHIP' line"
    echo "[gate] FAIL — refusing push."
    exit 1
fi
echo "  ✓ VERDICT: SHIP"

echo "[gate] Running pytest..."
if ! python3 -m pytest -q --tb=line; then
    echo "[gate] FAIL — pytest failed."
    exit 1
fi

echo "[gate] Running benchmark..."
if ! python3 benchmarks/run_benchmark.py >/dev/null; then
    echo "[gate] FAIL — benchmark script failed."
    exit 1
fi
if [[ ! -s benchmarks/BENCHMARK.md ]]; then
    echo "[gate] FAIL — benchmarks/BENCHMARK.md is missing or empty."
    exit 1
fi
echo "  ✓ benchmarks/BENCHMARK.md present"

echo "[gate] Scanning for secrets..."
if git grep -nE 'ghp_|pypi-AgEI|npm_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[A-Z0-9]{16}|Bearer ey[A-Za-z0-9._-]+|BEGIN PRIVATE KEY' -- ':!*.md' ':!LICENSE' ':!QA_REPORT.md' ':!scripts/'; then
    echo "[gate] FAIL — secret pattern found in source."
    exit 1
fi
echo "  ✓ no secrets found"

echo "[gate] PASS — all checks succeeded."
