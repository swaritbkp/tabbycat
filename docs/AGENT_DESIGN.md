# Agent design

Hello60 is a narrow agent: code decides, the model words. This page maps each agent practice to the code.

| Practice | How Hello60 does it | Where |
|---|---|---|
| Clear tool contracts | Typed endpoints and traced tools; pydantic schemas in and out; calculators return calc ids | `schemas.py`, `engine.py`, `calc.py` |
| Numbers never from the model | Calculators only; wording is rejected if it adds or changes a number | `calc.py`, `guard.number_guard` |
| Bounded loop | Coach asks at most 3 questions; 10 questions and 20 model calls per person | `knowledge/planning.yaml`, `limits.py`, `llm.SESSION_BUDGET` |
| State | One session document; only the current coach question can be answered; skips recorded | `store.py`, `pgstore.py`, `coach.py` |
| Idempotency | `Idempotency-Key` replays the first answer; approve never sends twice; booking slot unique | `obs.py`, `app.approve`, `db/schema.sql` |
| Timeouts and retries | 3 s connect, 8 s read; one retry with backoff on timeouts, 429 and 5xx | `llm._chat` |
| Fallbacks | Fallback model list, then deterministic code: keyword classifier, unchanged template | `llm.py`, `topics.classify` |
| Circuit breaker | After 3 failed calls, skip the model for 60 s | `llm.Breaker` |
| Input guardrails | PII redacted; injection phrases route to the host; the person's text is fenced in tags | `guard.py`, `llm.classify_llm` |
| Output guardrails | Topic must be a known id; wording may add no number, licence word or product word | `llm.output_ok` |
| Licence boundary | Per-host wording rules; distributor and RM hosts give facts and questions only | `config/host_profiles.yaml` |
| Human in the loop | The host reads, edits and approves every answer; edits are re-checked | `dashboard.py`, `app.approve` |
| Tracing | A span per flow step and per model call, with prompt id, version, outcome and latency; no personal data | `tracing.py`, `llm._chat` |
| Versioning | Prompts have id and version headers; the knowledge library has a version shown on every brief and on `/ready` | `prompts/*.md`, `knowledge/library.yaml` |
| Config safety | Every YAML file is type-checked with cross-references; the app will not start on a bad file | `config_check.py` |
| Evals in CI | 80 eval cases; CI fails on any miss | `evals/`, `.github/workflows/ci.yml` |
| Numbers checked twice | A second implementation, sharing no code, re-computes every persona to the rupee | `tests/test_independent.py` |

## Planning knowledge
Three files give the agent a planner's way of working without letting it give advice.

- `knowledge/planning.yaml`: the FPSB six-step process (understand, goals, analyse, develop, present, implement and monitor; Hello60 does steps 1 to 3), six planning areas in a planner's order, 18 coach questions chosen by signals, conversation rules, and meeting questions for the host.
- `knowledge/library.yaml` (v2): 25 knowledge points, each tied to an area, the signals that make it relevant and the rules it rests on. Examples: size the emergency fund to income steadiness; the two ways to size term cover; costly debt before investing; goal horizon and rebalancing; EPF, PPF and NPS roles; sequence risk near the stop age; new-regime tax as a meeting question; capital gains as the cost of any change; nominations and a will.
- `rules/rules.yaml`: 42 rules. Every outside fact carries a source link, what the source says, the date it was checked, what to confirm, and an expiry where the figure changes (tax rates by year, PPF by quarter, CPI by month).

**Signals** come only from calculator outputs and the money check: emergency short, idle cash, EMIs heavy against take-home, spending above take-home, term gap, job-tied or low health cover, dependants, single parent, variable or gig income, no savings yet, moved back from abroad, age 55 and over, within 10 years of the stop age, already financially free, goal gap, and a step-up that frees years. They pick the coach's next question and the brief's points: points triggered by this person's own signals come first, up to three per area; general points fill in up to two.

**What the knowledge never does:** name a product, fund, policy or insurer; give a number the calculators or a cited rule didn't produce; or tell a distributor's attendee what to do. Evals check all three.

## Planning methods (calculators, version 2)
Rules of thumb are gone. Emergency fund: 3 to 12 months by income type (salaried, variable, self-employed) and household (single, dual income, sole earner, single parent). Term cover: the family's share of spending, less a spouse's income, until the youngest is 25, as today's value, plus loans, minus cash and non-retirement savings; a life value check when income is given. Health cover: by city tier, family and age, with an own base policy kept apart from employer cover. Nothing unasked is assumed: an unknown stays unknown and the agent says so. Returns: 7% to 13% for shares, 5.5% to 7.5% fixed income. Retirement: health costs rise at 10%, child costs drop when the youngest is 22, spend includes EMIs once, which count in retirement only if they run past the stop age, and the first five years after stopping earn low returns. Debt: EMIs against take-home at four levels, and a flag when spending exceeds take-home. Details and worked examples: docs/FORMULAS.md.

## Conversation rules
Reflect back their own numbers before asking. One open question at a time. Plain words, no jargon unless they use it first. Never judge a past choice; ask what made them choose it. No product names. Any question can be skipped, and a skip is recorded as a skip.
