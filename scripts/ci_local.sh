#!/usr/bin/env bash
# Run everything GitHub CI runs, before pushing. Set TEST_DATABASE_URL to also run the suite on Postgres.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== lint";        ruff check .
echo "== config";      python3 -m hello60.config_check
echo "== docs";        python3 scripts/check_docs.py
echo "== chat parser"; node --test tests/js/parse.test.mjs | grep -E "^# (pass|fail)"
echo "== tests";       python3 -m pytest -q
if [ -n "${TEST_DATABASE_URL:-}" ]; then
  echo "== tests on Postgres"; DATABASE_URL="$TEST_DATABASE_URL" python3 -m pytest -q
fi
echo "== evals";       python3 -m evals.run_evals | tail -1
if command -v pip-audit >/dev/null; then echo "== pip-audit"; pip-audit -r requirements.lock --progress-spinner off; fi
if command -v bandit >/dev/null; then echo "== bandit"; bandit -q -r hello60 evals -ll; fi
echo "== secrets"
! grep -rnE "(sk-[A-Za-z0-9]{20,}|sk-agentcc-[A-Za-z0-9_-]{8,}|FI_(API|SECRET|GATEWAY)_KEY=[A-Za-z0-9])" \
  --include=*.py --include=*.yaml --include=*.yml --include=*.md --include=*.toml .
echo "ALL GREEN"
