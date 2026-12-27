# Hello60

**Turn a money talk into genuine onboarding, with an agent that never makes up a number.**
Future AGI Hacks, Track 01 (Real business problems). Team BilotaAI.

## Problem
After a money talk, people come up with their own questions and already hold money somewhere. Days later the distributor or RM calls a cold list, the call feels like a sales pitch, and people keep what they have. They move only for genuine value, never for gimmicks.

## What Hello60 does
1. People scan a QR at the end of the talk and answer five questions in 90 seconds, read back in lakh and crore.
2. They see their wealth at 60 and the age they could stop working, as honest ranges in today's rupees.
3. They ask their own question. Eight common topics are answered from their own numbers; everything else goes to the host.
4. An optional money check looks at cash, cover and goal: looks fine, worth discussing, ask in your meeting.
5. The host gets a cited needs brief, approves every answer, and follows up with value before any ask.

Works for a mutual fund distributor or bank RM (main version) and a SEBI-registered adviser (scoped version); only the licence settings change.

## Why it doesn't hallucinate
_(fill with final numbers before submission)_ Every number comes from tested code with a calc id. Facts come from a sourced rules library. The model only classifies the question and rewords a checked template, and a number guard rejects any wording that adds a number. Out-of-scope questions go to a person. Eval scores on a 90-case held-out set: Hello60 __ vs plain chatbot __.

## Future AGI
- **Tracing (traceAI):** every step and calculator is a span with its calc id. [link to one full run]
- **Evals and datasets:** 90-case held-out set; No Misselling, Advice Authority Boundary, Detect Hallucination, Intake Field Accuracy.
- **Knowledge base and prompts:** rules library and versioned prompts.
- **Gateway and guardrails:** personal-data masking, prompt-injection check, budget, failover.
- **Experiment:** the one fix, before and after.

## Run it
```bash
cp .env.example .env        # fill in keys; leave empty to run fully offline
make install
make test                   # 55 tests (calculators locked to the worked examples)
make evals                  # seed eval set
make run                    # http://localhost:8000/docs
# try: POST /sessions/demo/karan, then /sessions/{id}/question
```
Postgres (optional): `docker compose up -d db`, `pip install -e ".[db]"`, set `DATABASE_URL`. The schema in `db/schema.sql` is applied on start. CI runs every test twice, in memory and on Postgres.

## Layout
See `AGENTS.md` (rules and map), `docs/AGENT_DESIGN.md` (agent practices and planning knowledge), `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/TASKS.md`, `docs/EVALS.md`, `docs/PERSONAS.md`, `docs/SECURITY_PRIVACY.md`, `docs/DEMO_SCRIPT.md`, `docs/SUBMISSION_CHECKLIST.md`, `docs/FUTURE_AGI_SETUP.md`, `docs/DECISIONS.md`.

## Not advice
Numbers are illustrations, not promises. Hello60 does not recommend products. Personas in `demo/` are made up.
