#!/usr/bin/env bash
# Run everything GitHub CI runs, before pushing. Set TEST_DATABASE_URL to also run the suite on Postgres.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== lint";        ruff check .
if python3 -m mypy --version >/dev/null 2>&1; then echo "== types"; python3 -m mypy; fi
echo "== config";      python3 -m hello60.config_check
echo "== docs";        python3 scripts/check_docs.py
echo "== phone js";    node --check hello60/static/app.js
if [ -d memory-service/node_modules ]; then
  echo "== memory service"; (cd memory-service && npm run -s typecheck && npm test 2>&1 | grep -E "^# (pass|fail)")
fi
COV=""; if python3 -c "import pytest_cov" 2>/dev/null; then COV="--cov --cov-report=term:skip-covered"; fi
echo "== tests";       python3 -m pytest -q $COV
if [ -n "${TEST_DATABASE_URL:-}" ]; then
  echo "== tests on Postgres"; DATABASE_URL="$TEST_DATABASE_URL" python3 -m pytest -q
fi
echo "== evals";       python3 -m evals.run_evals | tail -1
echo "== conversations"; python3 -m evals.run_conversations 2>/dev/null | grep -v "^{" | tail -2
if command -v pip-audit >/dev/null; then echo "== pip-audit"; pip-audit -r requirements.lock --progress-spinner off; fi
if command -v bandit >/dev/null; then echo "== bandit"; bandit -q -r hello60 evals -ll; fi
echo "== secrets"
! grep -rnE "(sk-[A-Za-z0-9]{20,}|sk-agentcc-[A-Za-z0-9_-]{8,}|FI_(API|SECRET|GATEWAY)_KEY=[A-Za-z0-9])" \
  --include=*.py --include=*.yaml --include=*.yml --include=*.md --include=*.toml .
echo "ALL GREEN"
