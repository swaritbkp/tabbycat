# Agent design

Hello60 is a narrow agent with one brain, on the server: code decides and computes, the model reads and words
inside fences, and a policy gate checks every reply. The phone is a thin screen.

## The turn loop

```
  phone (thin)                         POST /sessions/{id}/turn  {text | action, value, contact?, turn, turn_id}
      |                                                   |
      |           repeat turn_id? -> first reply          v
      |           tap from an earlier turn? -> "that's from earlier" + current buttons
      |                                                   |
      |   perceive   agent/nlu.py      rules first: amounts, ages, skip, income, corrections, questions, yes/no,
      |                                what they want; the model (read_reply, route_message) only as a fallback,
      |                                JSON schema + pydantic, and a number it reads must exist in what was typed
      |   decide     agent/state.py    explicit stages and allowed moves; a move not in the table raises
      |              agent/loop.py     one handler per stage
      |   act        agent/tools.py    named, traced tools over service.py (read_back, your_sixty,
      |                                answer_question, coach_next, coach_record, money_check, free_slots,
      |                                book_meeting, email_numbers); only tools produce numbers
      |   check      agent/policy.py   grounding, licence words, promises, privacy, on every reply
      |   respond    agent/render.py   copy (agent/copy.py, no digits) filled with typed values that carry
      |                                their source; chips and input box are a pure function of saved state
      v                                                   |
  replies, cards, chips, input  <-------------------------+   save (optimistic lock, one retry)
                                                              transcript entry (redacted), span, metrics
```

Contact details take a separate path: the contact card posts them with the turn, they go straight to the
contacts table (with consent) in one transaction with the slot and the brief, and they never enter the
transcript, the logs or a model. Typing an email into the chat is answered with "please use the short form".

| Practice | How Hello60 does it | Where |
|---|---|---|
| One brain | Every client sends text or taps to one loop; the browser reads nothing itself | `agent/loop.py`, `static/app.js` |
| Explicit state | Stages and allowed moves in a table; fuzzed conversations prove no reply needs a move outside it | `agent/state.py`, `tests/test_agent.py` |
| Tool contracts | Named, described, traced tools; one service layer shared with the REST API | `agent/tools.py`, `service.py` |
| Numbers never from the model | Agent copy has no digits (a test fails if it does); every number is a typed value naming its source; model rewording must keep the checked text's numbers and units | `agent/copy.py`, `agent/render.py`, `guard.py` |
| Model where it is safe | Reads messy replies and routes free messages with JSON schemas; the person confirms every number on the read-back card | `llm.read_reply`, `llm.route_message`, `prompts/` |
| One policy gate | Grounding, licence words, promises (negation-aware), privacy, for every reply; failures revert to the checked text and are logged and counted | `agent/policy.py` |
| Injection | Text that reads like instructions is never read as an answer or a question at any stage | `guard.looks_like_injection`, `agent/loop.handle` |
| Stale and double taps | Chips are tied to the current stage; repeated turn ids get the first reply | `agent/loop.allowed`, `Session.seen` |
| Safe saves | Optimistic lock on every session save; booking commits slot, contact, consent and brief together | `store.py`, `pgstore.py` |
| Bounded loop | Coach asks at most 3 questions; 10 questions and 20 model calls per person; 60 turns a minute | `knowledge/planning.yaml`, `limits.py`, `llm.SESSION_BUDGET` |
| Timeouts, retries, fallbacks | 3 s connect, 8 s read; one retry; fallback models; then deterministic code; circuit breaker | `llm.py` |
| Human in the loop | The host reads, edits and approves every answer; edits are re-checked | `dashboard.py`, `app.approve` |
| Observability | One `agent_turn` span per turn with `session.id`, stage, intent, how it was read, tools and policy events; a span per tool and model call; `/metrics`; a redacted transcript per conversation | `tracing.py`, `metrics.py`, `GET /sessions/{id}/transcript` |
| Self-description | `GET /agent`: loop, stages, tools, policy checks, prompt versions, model jobs and limits | `agent/loop.card` |
| Versioning | Prompts, knowledge, assumptions and agent version recorded and shown in the transcript | `prompts/*.md`, `knowledge/library.yaml`, `config/assumptions.yaml` |
| Evals in CI | 80 single-turn cases and 44 whole conversations (golden, Pankaj's ten, red team, robustness, every persona) with a grounding score; CI fails on any miss | `evals/`, `.github/workflows/ci.yml` |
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
