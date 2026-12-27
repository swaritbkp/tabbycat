# Architecture

## Principles
- Deterministic core, narrow model. Code does every number, every rule lookup and every routing decision that matters. The model only classifies a question (with a keyword fallback) and rewords a checked template (with a number guard).
- One orchestrated flow, the same for every host. The host profile changes wording, labels, disclaimers and what may be shown, nothing else.
- Every number and fact is cited: calc ids from `calc.py`, rule ids from `rules/rules.yaml`.
- Fail safe: if the gateway, the model or tracing is down, the app still answers from code and routes the rest to the host.

## Components
```
 Phone (QR) ──► FastAPI (hello60.app)
                 │
                 ├─ money.parse_money ── read-back ── confirm
                 ├─ engine.run_planning_engine ── calc.* (SIXTY_A/B, FREEDOM, GAP)      [traced tool]
                 ├─ topics.answer
                 │    ├─ guard (PII mask, injection) → adviser-only keywords → chip → llm.classify (gateway) → keyword fallback
                 │    ├─ compose(topic): rules.yaml (general) + calc (yours) + host part
                 │    └─ llm.word_answer → guard.number_guard (reject new numbers)
                 ├─ second_look.build ── engine.second_look ── calc.idle_cash, cover_check, gap_to_goal [traced tool]
                 ├─ booking / email opt-in ── store.contacts (only personal data)
                 └─ brief.draft ── host dashboard ── approve ── followup.send_email
 Future AGI: traceAI spans on every step · gateway (guardrails, budget, failover) · evals and datasets · experiment for the fix
 Storage: Postgres (sessions, questions, look_items, contacts, bookings, briefs, consent_log)
```

## Sequence (attendee)
1. `POST /sessions` → random session id; consent recorded.
2. `POST /sessions/{id}/answers` → parsed values and read-back lines; ambiguous numbers ask "Did you mean ₹1,500 or ₹1,50,000?".
3. `POST /sessions/{id}/confirm` → Sixty A and B ranges in today's rupees, freedom age range, caveat.
4. `POST /sessions/{id}/question` (repeatable) → three-part answer or "for your host".
5. `POST /sessions/{id}/second-look` → keep / review / ask items with the profile's labels.
6. `POST /sessions/{id}/booking` or `/email` → brief drafted for the host.
7. Host: `GET /host/briefs`, `POST /host/briefs/{id}/approve` → approved answer emailed.
8. `DELETE /sessions/{id}` → person's data removed and the delete logged (DPDP).

Also: `GET /explain/{calc_id}` for the "explain this number" tap; `POST /sessions/demo/{persona_id}` for preloaded personas; `GET /disclosures` for the profile's lines.

## Data model
See `db/schema.sql` and `hello60/pgstore.py`. A session is one JSON document; personal data is isolated in `contacts`; deleting a session cascades; a unique slot column stops double booking across servers. Traces carry only the session id, ages and amounts.

## Host profiles
`config/host_profiles.yaml`: `mutual_fund_distributor` (default), `bank_rm`, `sebi_ria` (scoped version). Switch with `HELLO60_PROFILE`. Distributor and RM: "Money check", "Needs brief", no plan, "not investment advice". Adviser: "Second look", "Brief", plan may follow after approval.

## Savings mix
One tap: "How much of your savings is in mutual funds or shares?" (hardly any 10%, about a quarter 25%, about half 50%, most 75%). Skipped: 100 minus age, kept between 30% and 70%. After stopping work: 30% equity.

## Scaling and reliability (for the jury's questions)
- Stateless API behind any process manager; sessions in Postgres; a talk of 300 people is about 2,000 requests over 10 minutes, well within one small instance.
- Calculators are pure functions: microseconds each; no model call on the hot path except optional classification and rewording.
- Gateway gives failover between models and a per-event budget; the app degrades to deterministic answers if both fail.
- Rate limit per session id and per IP on write routes (task T-12).
- Tracing: flow steps use `tracing.step()` inside endpoints (not decorators, so FastAPI keeps signatures); calculators are traced tools.
- The in-memory store is single-process; run one worker until PostgresRepo (T-05) lands.
