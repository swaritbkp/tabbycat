# AGENTS.md: rules for any coding agent working on Hello60

Read this before writing code. It applies to Claude Code, Antigravity, Cursor or any other agent, and to humans.

## What Hello60 is
A distributor, bank RM or SEBI-registered adviser gives a money talk. People scan a QR, answer five questions, see their wealth at 60 and freedom age as ranges, ask their own question, and get an honest money check on cash, cover and goal. The host gets a cited brief, approves every answer, and follows up in a way that earns trust. Goal: genuine onboarding, not a booked slot.

## Non-negotiables
1. **The model never produces a number.** Every number comes from `hello60/calc.py` or `hello60/money.py`, carries a calc id, and is unit-tested. Model text passes `guard.number_guard`; if it adds a number, the template text is used instead.
2. **No advice beyond the host's licence.** Never write "buy", "sell", "switch", a fund or policy name, or a return promise in any user-facing text. Distributor and RM profiles also never say "adviser", "advice", "financial plan" or "portfolio review" (see `config/host_profiles.yaml` `never_say`; `tests/test_profiles.py` enforces it).
3. **Everything outside the eight topics goes to the host.** Do not widen topics without a spec change.
4. **Personal data stays out of traces, logs and evals.** Only random session ids, ages and amounts. Mask with `guard.redact_pii` before any model call. Name and email live only in `contacts`.
5. **The host approves before anything is sent.** No email leaves without approval.
6. **Config, not code, for compliance.** Licence wording, disclaimers and labels live in `config/host_profiles.yaml`. Assumptions live in `config/assumptions.yaml`. Facts live in `rules/rules.yaml` with a source. Planning knowledge lives in `knowledge/`, and every knowledge point cites rules. `python -m hello60.config_check` must pass.
9. **The coach asks, it never advises.** Coach questions are open, one at a time, within every licence, and chosen by calculator signals; no model in the discovery loop.
7. **Indian terms.** ₹ with Indian grouping, lakh and crore, monthly by default with a yearly switch, IST, +91.
8. **No gimmicks.** No scores, badges, countdowns, live counters, fake progress or cartoon pictures.

## How to work
- Small pull requests, one task id each (see `docs/TASKS.md`). Title: `T-07: topic classifier fallback`.
- Write or update a test first for any calculator, parser, guard or routing change. `make test` must stay green.
- Run `make evals` and `make check` before every merge to main; paste the summary in the PR.
- Changing `knowledge/library.yaml`? Bump its `version` and add an entry to `CHANGELOG.md`.
- New user-facing text goes through `tests/test_profiles.py` for all three profiles.
- Type hints everywhere; pure functions in `calc.py`; no global state except the repo.
- Never commit `.env`, keys or real personal data. Demo personas are made up (`demo/personas.json`).
- If a rule in `rules/rules.yaml` has `status: draft`, do not present it as verified in the demo; Swarit verifies sources.

## Map
```
config/            assumptions, host profiles, eight topics, host availability
rules/rules.yaml   facts with sources, evidence, expiry (cited by id)
knowledge/         planning.yaml (six steps, areas, coach questions), library.yaml (cited points, versioned)
prompts/           two narrow prompts with id and version headers: classify, reword
hello60/
  money.py         Indian money parser and formatting
  calc.py          all calculators (calc ids: SIXTY_A, SIXTY_B, FREEDOM, GAP, IDLE, COVER, SPEND_AT_STOP, SAVINGS_ALONE)
  engine.py        run_planning_engine, second_look (traced tools)
  topics.py        classify and answer in three parts
  second_look.py   money check lists (keep / review / ask)
  brief.py         host brief on the six planning steps, every line cited
  coach.py         planning signals, discovery questions, knowledge points
  dashboard.py     host sign-in, edit with checks, approve and send
  slots.py, ics.py meeting slots and calendar file
  limits.py        abuse limits
  obs.py           request ids, JSON logs, idempotency, error envelopes
  config_check.py  typed validation of every YAML file
  followup.py      approved-answer email
  guard.py         PII masking, injection check, number guard
  llm.py           gateway calls: timeouts, retry, fallback, breaker, budget, output guard
  tracing.py       Future AGI traceAI
  store.py         repository interface and in-memory store
  pgstore.py       Postgres store
  memory.py        client for the memory service: remember, return code, update, forget (off when unset)
  app.py           FastAPI routes (attendee, coach, demo personas, explain, host, health and ready)
evals/             seed cases and runner (fails on any miss)
memory-service/    TypeScript service on Omega Memory; only hello60/memory.py calls it, with a token
scripts/           check_docs.py (docs match the code)
docs/              architecture, API, tasks, evals, demo, privacy, personas, submission
```

## Definition of done for any task
Tests pass, `make check` clean, evals unchanged or better, no new `never_say` words, traces show the new step with its calc ids, docs updated if behaviour changed.
