# Changelog

## 0.5.0 (Dec 27, 2026)
- Calculators version 2: planning methods replace rules of thumb. Emergency fund by income type and household (3 to 12 months); term cover by family needs (support until the youngest is 25, less spouse income, plus loans, minus cash and non-retirement savings) with a life value check; health cover by city tier, family and age, own base kept apart from employer cover, super top-up for the rest; wider return bands (shares 7 to 13%, fixed 5.5 to 7.5%); sequence risk (first five years after stopping at low returns); retirement spending with 10% health inflation, child costs ending and EMIs only if they run past the stop age; EMI-to-income levels and a spending-above-income flag; already-free check.
- Money check takes optional income, household, income type, city, youngest dependant's age, spouse income, retirement savings, child costs, EMI end age and moved-back-from-abroad; unknowns fall back to the cautious choice.
- 9 edge personas (no savings, overspending, 55 and over, single parent, moved back from abroad, gig income, very high EMIs, already free, variable pay with no dependants); 7 new coach questions and 7 knowledge points for them.
- A second implementation of every method in the tests, sharing no code with the calculators, agrees with all 17 personas to the rupee.
- 7 old rules replaced or merged; 11 new rules with sources (Aon medical trend, NSE index data, insurer sum-insured guidance, the 3-6-12 emergency guideline, lender FOIR).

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
