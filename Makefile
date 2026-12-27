.PHONY: install test evals datasets run ui db fmt check ci
install:  ; python3 -m pip install -r requirements.lock && python3 -m pip install -e ".[dev]"
test:     ; python3 -m pytest -q
evals:    ; python3 -m evals.run_evals && python3 -m evals.run_conversations
datasets: ; python3 -m evals.export_datasets   # Future AGI upload files -> evals/results/fi_*.csv
baseline: ; python3 -m evals.run_evals --baseline
run:      ; uvicorn hello60.app:app --reload --port 8000
ui:       ; python3 scripts/ui_walk.py      # needs make run, playwright, CHROMIUM=/path/to/chromium; AXE=axe.min.js adds accessibility checks
db:       ; docker compose up -d db && psql "$$DATABASE_URL" -f db/schema.sql
fmt:      ; ruff check --fix . && ruff format .
check:    ; ruff check . && python3 -m hello60.config_check && python3 scripts/check_docs.py
ci:       ; ./scripts/ci_local.sh
