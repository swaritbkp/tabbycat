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
6. **Config, not code, for compliance.** Licence wording, disclaimers and labels live in `config/host_profiles.yaml`. Assumptions live in `config/assumptions.yaml`. Facts live in `rules/rules.yaml` with a source.
7. **Indian terms.** ₹ with Indian grouping, lakh and crore, monthly by default with a yearly switch, IST, +91.
8. **No gimmicks.** No scores, badges, countdowns, live counters, fake progress or cartoon pictures.

## How to work
- Small pull requests, one task id each (see `docs/TASKS.md`). Title: `T-07: topic classifier fallback`.
- Write or update a test first for any calculator, parser, guard or routing change. `make test` must stay green.
- Run `make evals` before every merge to main; paste the summary in the PR.
- New user-facing text goes through `tests/test_profiles.py` for all three profiles.
- Type hints everywhere; pure functions in `calc.py`; no global state except the repo.
- Never commit `.env`, keys or real personal data. Demo personas are made up (`demo/personas.json`).
- If a rule in `rules/rules.yaml` has `status: draft`, do not present it as verified in the demo; Swarit verifies sources.

## Map
```
config/            assumptions, host profiles, eight topics
rules/rules.yaml   facts with sources (cited by id)
prompts/           two narrow prompts: classify, reword
hello60/
  money.py         Indian money parser and formatting
  calc.py          all calculators (calc ids: SIXTY_A, SIXTY_B, FREEDOM, GAP, IDLE, COVER, SPEND_AT_STOP, SAVINGS_ALONE)
  engine.py        run_planning_engine, second_look (traced tools)
  topics.py        classify and answer in three parts
  second_look.py   money check lists (keep / review / ask)
  brief.py         host brief, every line cited
  followup.py      approved-answer email
  guard.py         PII masking, injection check, number guard
  llm.py           gateway calls (Future AGI Agent Command Center)
  tracing.py       Future AGI traceAI
  store.py         repository (memory now, Postgres task T-05)
  app.py           FastAPI routes (attendee, demo personas, explain, host briefs)
evals/             seed cases and runner
docs/              architecture, API, tasks, evals, demo, privacy, personas, submission
```

## Definition of done for any task
Tests pass, `ruff check .` clean, evals unchanged or better, no new `never_say` words, traces show the new step with its calc ids, docs updated if behaviour changed.
