# Changelog

## 0.4.0 (Dec 27, 2026)
- Deeper planning knowledge: 18 new sourced rules (new-regime tax, capital gains, EPF tax limit, PPF, NPS exit, health waiting periods, nominations, fund categories) and method rules; `knowledge/library.yaml` v1 with 18 cited points by planning area, used in the brief.
- Two new coach questions: EMI load and income steadiness.
- Pipeline: typed config validation with cross-references (app fails fast), request ids, JSON logs without personal data, idempotency keys, error envelopes, `/ready`, `.env` loading.
- Tests: load test (120 people at once, server p95 under 250 ms) and failure tests (flaky or slow model, failing storage).
- Postgres connection pool.
- Supply chain: `requirements.lock`; CI adds a config check, a docs check, pip-audit, bandit and a secret scan.
- Evals: 70 cases, adding knowledge points, licence and grounding checks.

## 0.3.0 (Dec 27, 2026)
- Discovery coach: up to three open questions, one at a time, chosen from the person's numbers (six-step process, six areas, SPIN).
- Brief laid out on the six planning steps.
- Model calls: short timeouts, retry, fallback models, circuit breaker, per-person budget, fenced input, output guard, versioned prompts.
- Approve API takes the answer in the body, re-checks edits and never sends twice.
- Postgres storage (T-05), abuse limits (T-12), host dashboard (T-11), booking slots and calendar file (T-13), sources for every outside rule (T-08 support).

## 0.2.0 (Dec 27, 2026)
- Starter pack: money parser, calculators, API, eight topics, money check, brief, three host profiles, demo personas, seed evals.
