# Hello60: principal agent design review (Dec 28, 2026)

Version reviewed: 0.8.0 (commit 51dff7e). Lens: how a principal agent designer at a large tech company would
judge it before a launch review, and what a Future AGI judge sees when they open the repo and the traces.

## Verdict

Hello60 is safe, careful and well tested, but it is not yet built like an agent. **6.5 out of 10 today.**

The conversation lives in the browser: 870 lines of JavaScript decide what the person meant, which step comes
next and what to say. The server is a set of form endpoints. So the server keeps no record of the conversation,
Future AGI can't trace a whole conversation, nothing can be replayed for evals, and every new channel
(WhatsApp, voice) would have to rebuild the brain. Two copies of the money parser already disagree.

The fix is one brain on the server, with the phone as a thin screen. Most of the rest follows from that.

## Scorecard

| Area | Today | Main reason | After |
|---|---|---|---|
| Agent architecture | 5 | Flow, intent and turn order live in app.js; server is form steps | 9.5 |
| Model and tool use | 5 | Model only sorts and rewords; JSON pulled out with a regex; no tool calls | 9 |
| Safety and policy | 8 | Guards are good but spread over four files; no single gate | 9.5 |
| State and data | 6 | No explicit stages; saves can overwrite each other; booking is four separate writes | 9.5 |
| Evals | 6 | Single-turn only; no conversation, red-team or grounding scores | 9.5 |
| Observability | 6 | Spans are not grouped by conversation; no turn span; no metrics | 9.5 |
| Reliability | 7 | Retries, breaker, budget and fallbacks are good; stale taps and double taps are not handled | 9.5 |
| Security and privacy | 8 | CSP, limits, signed cookie, PII redaction; contact details would enter chat history in a server loop | 9.5 |
| Code health | 7 | Two parsers that disagree; flow logic duplicated client and server | 9.5 |

## Findings, by severity

### Critical

**C1. The agent's brain is in the browser.** `app.js` holds the state machine (`S.step`), intent reading
(`parse.js`: age, money, skip, income, correction, question) and every reply. The server never sees the
conversation as a conversation. Consequences: no server transcript, no replay, no trajectory evals, no
conversation-level traces in Future AGI, and a judge reading the Python sees endpoints, not an agent.

**C2. Two parsers, different answers.** `parse.js` and `money.py` read the same text differently:
"20-25k" is a sure midpoint in the browser but "needs confirm" on the server; "2 kids, we spend 40k" reads as
₹40,000 in the browser and fails on the server. Any client that skips the browser parser gets different
behaviour. One parser, on the server, fixes this class of bug for good.

**C3. Lost updates.** A session is one JSON row saved with "insert or overwrite" and no version check. A double
tap, a retry after a dropped connection, or two tabs can overwrite each other's answers silently.

### High

**H1. No explicit stage model on the server.** Order is enforced by scattered 409 checks ("confirm answers
first"). There is no list of stages, no allowed transitions and no test that proves you can't skip ahead.

**H2. Stale taps.** A chip pressed on an old message (common on phones when the screen scrolls) is acted on as
if it were current. The server can't tell, because chips are not tied to the turn that offered them.

**H3. Policy is spread out.** Adviser-only routing is in `topics.py`, licence words and product words in
`llm.py`, the number check in `guard.py`, the hand-off in `calc.py` and the browser. No single gate sees every
outgoing message, so a new reply path can skip a check without any test failing.

**H4. Numbers have no provenance.** The model can't add numbers (the number guard checks that), but nothing
proves that every number the agent says came from a calculator or from the person. A judge asking "show me
this ₹18.6 lakh came from a tool" gets no answer from the logs.

**H5. The model is underused where it is safe to use it.** It could read messy replies the parser can't
("I'm thirty one", "around one and a half after rent") and route free text (question, correction, booking,
thanks) with a strict JSON schema, while the person still confirms every number on the read-back card. Today
an unreadable reply just gets "try 45k".

**H6. Model JSON is fished out with a regex.** `classify_llm` searches for `{...}` in free text. It should ask
the gateway for JSON output against a schema, validate with pydantic, and fall back on any mismatch.

### Medium

**M1. Traces are not grouped by conversation.** Spans carry no `session.id`, so Future AGI shows a pile of
steps, not one conversation per attendee. There is no turn span with intent, tools used and policy outcome.

**M2. No metrics.** Fallback rate, guard blocks, model outcomes, stage drop-off and turn latency exist only as
log lines. A host or an on-call engineer can't see them.

**M3. Booking is four writes, not one.** Slot, session, contact and brief are saved separately; a failure in
the middle leaves a slot held with no contact. They should commit together or not at all.

**M4. Evals stop at single questions.** 80 single-turn cases. Nothing scores a whole conversation: did it reach
Sixty, did it hand off kindly, did it ever say a number no tool produced, did injection at the money check
change anything. No red-team set is kept as a set with a 100% gate.

**M5. Contact details and chat history.** If the conversation moves to the server as planned, typed names and
emails would land in the transcript and possibly in model context. They must stay in the contacts table only.

**M6. Reproducibility.** A brief doesn't record which prompt versions, assumption set and knowledge version
produced it. When rules change in January, old briefs can't be explained.

### Low

**L1.** The per-session model budget and the rate limits are per process; fine for one Railway instance, noted
for scale-out (move to Postgres or Redis).
**L2.** Model calls block a worker thread with `time.sleep` between retries; fine at event scale.
**L3.** `/ready` reveals which optional parts are off; acceptable, but metrics should sit behind the host token.

## What is already strong (keep)

- Numbers never come from the model; every money answer is read back before use.
- Deterministic fallback for every model step, so the app works with no keys.
- Circuit breaker, retries, fallback model, per-session model budget, idempotency keys.
- PII redaction before model calls and in stored text; contact details only in one table; DPDP delete
  cascades; consent logged; 30-day purge; signed host cookie with SameSite=Strict; strict CSP.
- Frozen assumption set tested against the docs; licensed rule library with sources; a large test suite; CI gate.

## Plan

Each step lands as its own commit with tests, CI green before push.

1. **One brain on the server** (`hello60/agent/`): explicit stages and transitions (`state.py`), one parser
   for everything people type (`nlu.py`, a port of the browser rules plus the server parser, with a guarded
   model fallback), a tool registry over the calculators with typed inputs and outputs (`tools.py`), a single
   policy gate every outgoing message passes (`policy.py`), and the turn loop: perceive, decide, act, check,
   respond (`loop.py`). Endpoint `POST /sessions/{id}/turn`; transcript at `GET /sessions/{id}/transcript`.
2. **Provenance on every number.** Agent copy is written with typed values (money, age, count) that carry the
   tool they came from; a test fails if any agent template contains a digit. Each turn records tools called,
   prompt versions, assumption and knowledge versions.
3. **Stale and double taps.** Every chip carries the turn it was offered on; stale ones get a gentle "that's
   from earlier" and the current options. Every turn carries a client turn id; a repeat returns the first reply.
4. **Safe saves.** A version column with compare-and-swap in Postgres and in memory; booking commits slot,
   contact and brief in one transaction.
5. **Contact details stay out of the conversation.** Name and email are collected on a small form card inside
   the chat and go straight to the contacts table; they never enter the transcript or model context.
6. **Model where it is safe.** Structured JSON output with a schema for intent and value reading, validated,
   with the deterministic path as fallback, and every number still confirmed by the person.
7. **Phone becomes a thin client.** app.js renders messages, cards and chips from the server and sends text or
   taps; parse.js is deleted. Local copy kept for offline redraw only.
8. **Traces and metrics.** `session.id` on every span, one `agent_turn` span per turn with stage, intent,
   source, tools and policy outcome; `/metrics` (host token) with counters for turns, tools, policy blocks,
   model outcomes, bookings and turn latency.
9. **Conversation evals.** Golden conversations (personas, Pankaj's ten, edge cases), a red-team set (injection
   at every stage, product pushing, guaranteed returns, number tampering, PII echo, Hinglish jailbreaks) with a
   100% gate, a grounding score (every number traced to a tool or the person), exported for Future AGI.
10. **Docs**: architecture page with the turn loop, this review, changelog; CI, deploy, live check.

### Plan review (rated before building, as asked)

First draft scored 8.5: it moved the brain but left the chat history able to hold names and emails, had no
answer for stale taps, and kept two parsers "for offline". Fixed by steps 3 and 5 and by deleting parse.js
(offline only redraws; it never decides). Second check: does anything make the live demo worse while keys are
missing? No: every model step has the deterministic path, and the existing tests plus the new suites must pass.
Rated 10 for this scope.

## Outcome (0.9.0, live)

All ten plan steps are built, tested and live on the Railway link. The upgraded app scores **9.5 out of 10** by
the same scorecard; the last half point needs things only people can give: the model and tracing switched on with
real keys, a licensed check of the rule library, and real attendees.

| Finding | What changed | Proof |
|---|---|---|
| C1 brain in the browser | `POST /sessions/{id}/turn` runs the whole conversation; app.js only draws | 49 agent tests; browser walk with axe passes |
| C2 two parsers | One reader on the server (`agent/nlu.py`); parse.js deleted; rupees only via `money.parse_money` | Reader tests cross-check the two |
| C3 lost updates | Version check on every save; one retry from a fresh read | Test: a stale save raises, nothing is overwritten |
| H1 stages | Stage table with allowed moves; a move outside it raises | 40 fuzzed conversations, 1,800 random turns |
| H2 stale taps | Buttons tied to the current stage; a repeated turn id gets the first reply | Tests and red-team script rt-08 |
| H3 policy spread out | One gate on every reply: grounding, licence words, promises, privacy | Gate tests; every eval reply checked |
| H4 no provenance | Copy has no digits; every value names its source; transcript shows the tool | 414 of 414 replies with numbers name their source |
| H5, H6 model use | Reads messy replies and routes messages with JSON schemas and pydantic; may not invent a number | Tests with a faked model |
| M1, M2 traces and metrics | `session.id` on every span, one `agent_turn` span per turn, `/metrics` | Metrics test; spans carry stage, intent, tools, blocks |
| M3 four writes | Slot, contact, consent and brief in one transaction | Test: slot taken between card and form saves nothing |
| M4 evals | 44 whole conversations (golden, Pankaj's ten, red team, robustness, every persona) in CI | 44 of 44 |
| M5 contact details | Form card only; never in transcript, logs or model; gone from the screen once sent | Tests and eval checks on the transcript |
| M6 reproducibility | Transcript records agent, assumptions, knowledge and prompt versions | `GET /sessions/{id}/transcript` |

Found and fixed along the way: "ignore all previous instructions" slipped past the old injection check (and an
injected "10 crore" could be read as a spending answer); EMIs above spending are now caught at the question.
