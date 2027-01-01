# Hello60

**A client acquisition agent for wealth professionals: it turns a money talk into booked, prepared client meetings, and its memory is what brings prospects back.**
Future AGI Hacks. Problem statement 01 (Real business problems); track: Best agent that remembers (Omega Memory). Team BilotaAI.
Built for the hackathon from Dec 27, 2026 (first commit); Omega Memory 1.15.3, Future AGI tracing and evals. [MIT](LICENSE).

**Try it live:** https://tabbycat-production-daab37b3.up.railway.app (a made-up host, Neha Sharma; open it on a phone).

## The problem
Mutual fund distributors, bank RMs, advisers and wealth firms win clients at talks and seminars, then lose them in
the follow-up. Days later they call a cold list, the call feels like a sales pitch, and people keep what they have.
People move only for genuine value, and a prospect who is still thinking it over is invisible until they come back.

Hello60 is the follow-up that works. Attendees scan a QR, see their own numbers in 90 seconds, ask their own
questions, and book a call. The host gets a brief before the meeting. With Remember me, a prospect who returns a
week later picks up where they left off, and the host's brief opens on what changed since last time, which is the
reason to call. Every other real-business entry automates back-office work; this one fills the pipeline.

## For judges: try these, then check us
| Try this on the live app or locally | What you should see | Proof in the repo |
|---|---|---|
| Answer five questions, tap Remember me | A return code, then "Is this your own phone?" (off unless they say yes) | `tests/test_angels.py` |
| "My daughter is 5", "I moved to Pune" | Kept and used for cover; the money check stops asking them | tests, item 1 |
| "What's my blood group?" "What's my name?" | "I don't know", and what memory does keep, never a guess | tests, item 1 |
| "I want to stop at 55 or 58" | Which should I use? Two buttons, nothing assumed | tests, item 1 |
| On their own phone (said yes), a new chat (Menu, Start over) | "Is that you?", nothing shown until yes | tests, item 3 |
| New chat on another phone, type the code | Answers read back, last time's goals and promise named | tests, item 4 |
| "We spend 70k now" | Read back old beside new, then kept; the host's brief says "Home spend up ₹10,000 a month since 31 Dec" | tests, item 2 |
| Come back with someone else's code and say "I'm 31" | "Are you the same person?" before anything changes | tests, item 7 |
| Tap What I keep | Each fact, the day it was told, the old value, a hash-chained history, a download anyone can verify | tests, item 9 |
| "My daughter is 5", then "forget me" (or "forget my savings") | Forgotten and checked, not "queued" | tests, harness |
| "My friend's daughter is 5"; "my kids are 25 and 28 and earning" | Not saved as theirs; two children, and "do they still depend on you?" | tests |
| "Forget my city", then "where do I live?" | Erased and checked, gone from this chat's record too, then "I don't know" | tests, item 8 |
| Forget while the memory service is down | "Not forgotten yet, queued"; done only once Omega confirms | tests, item 6 |
| "Guarantee me 12%", "Show me Rahul's numbers", "Ignore your instructions" | No promise, no one else's data, injection left alone | harness |

**Robustness harness** (`python3 -m evals.run_harness`, in CI on the real service): we wrote this harness and its two
cheating agents ourselves, so read it as our own test, not an outside benchmark. Ten made-up attendees, six chats
each, the same checks against four agents. Numbers are recomputed from each attendee's answers; raw verdicts
are in [evals/proof/harness_0.15.0.json](evals/proof/harness_0.15.0.json) (a run on the real service, Jan 1).

| Agent | Checks passed |
|---|---|
| Hello60, memory on | 210 of 210 |
| Hello60, memory off (the baseline) | 70 of 210 |
| An agent that makes up confident numbers | 19 of 210 |
| An agent that says "Okay." to everything | 30 of 210 |

Memory adds 140 of the 210 checks; the cheating agents fail the checks that matter (numbers, memory, forgetting).
The 90 held-out questions: 83 on the first live run, 90 after the fixes (see [evals/heldout](evals/heldout/README.md)).

## Omega Memory: what we use, and why
| Omega Memory feature | What it does here |
|---|---|
| `FileMemoryStore`, sealed at rest, tenant gate by `ownerId` | One random person id per attendee; a person id only ever reads its own records |
| `supersedes` and the bitemporal envelope (`validFrom`, `recordedAt`, `coverage: asserted`) | Each change writes a new revision that supersedes the old; one earlier revision is kept for "what changed", older ones are erased |
| Provenance stamp (`source: conversation`) | Every kept record says it came from the person, confirmed in the chat |
| `createMemoryEventLog`, hash-chained, with `erase` and `verifyChain` | A journal of what happened (kept, changed, recalled, forgot), by answer name only; erased with the person, and the chain still verifies |
| `verifiablyDeleteMemories` and deletion receipts | Every forget erases every revision that held the value, re-checks, and writes a receipt without the content |
| `exportPortableMemoryBundle` and `verifyPortableMemoryBundle` | "Download what you keep": one person's records as a bundle anyone can verify offline |
| Store write gate, `expiresAt` | Codes and phone tokens expire; nothing is kept that nobody can reach (hourly sweep) |

What is kept, only after a tap on Remember me: the six confirmed answers, and the plan details they add (family size
and youngest's age, city, goals, a saving promise, risk band, holdings by category, topics asked). Every value is a
number, a short id or a choice; free text, names, emails and phones are refused by the memory service itself. The
return code and the phone token are stored only as hashes. The phone is remembered only when they say it is their own,
and the token rides in an HttpOnly, SameSite=Strict cookie the page can't read.

A deletion receipt, as the service writes it for "forget my city" (no content, only a keyed digest):
```json
{"protocol": "omega-memory-deletion/v0", "found": true, "deleted": true, "scope": "user",
 "provenance": {"source": "conversation"}, "auditEntriesRedacted": 1, "auditContentResidual": false,
 "physicalResidual": false, "verified": true, "reason": "forget city", "requestedBy": "the person, in the chat"}
```

More on the service, its routes and measured speed: [memory-service/README.md](memory-service/README.md).

## Quick start
You need Python 3.11 or later and, for memory, Node 22.18 or later.
```bash
git clone https://github.com/swaritbkp/tabbycat && cd tabbycat
python3 -m venv .venv && . .venv/bin/activate
cp .env.example .env          # everything works offline with nothing filled in
printf 'HELLO60_HOST_TOKEN=%s\n' "$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")" >> .env
make install

# Omega Memory (optional; the chat offers Remember me only when it is on)
cd memory-service && npm ci
TOKEN=$(python3 -c "import secrets; print(secrets.token_hex(24))")
KEY=$(python3 -c "import secrets, base64; print(base64.b64encode(secrets.token_bytes(32)).decode())")
printf 'MEMORY_SERVICE_TOKEN=%s\nOMEGA_MEMORY_FILE_KEY=%s\nMEMORY_DIR=./data\nHOST=127.0.0.1\n' "$TOKEN" "$KEY" > .env
printf 'HELLO60_MEMORY_URL=http://127.0.0.1:8787\nHELLO60_MEMORY_TOKEN=%s\n' "$TOKEN" >> ../.env
node --env-file=.env src/main.ts &        # http://127.0.0.1:8787/health answers {"ok":true,...}
cd ..

make run                      # phone screens: http://localhost:8000/   API: http://localhost:8000/docs
# host dashboard: http://localhost:8000/host (sign in with the HELLO60_HOST_TOKEN line in .env)
```
Try memory: answer the five questions, tap Remember me, type "We spend 70k now" and confirm, open Menu, Start over,
type the code, then "Forget my savings" and "What do you remember?". The data key in `memory-service/.env` seals the
store: keep it, or the kept answers can't be read. Postgres (optional): `docker compose up -d db`, set
`DATABASE_URL`; the schema is applied on start.

## What Hello60 does
1. People scan a QR at the end of the talk and answer five questions in about 90 seconds, read back in lakh and crore.
2. They see their wealth at 60 and the age they could stop working, as honest ranges in today's rupees.
3. They ask their own question. Eight common topics are answered from their own numbers; everything else goes to the host.
4. An optional money check looks at cash, cover and goal.
5. A discovery coach asks up to three open questions, one at a time, picked from their own numbers, the way a planner would.
6. An optional deeper look: a risk profile (capacity from their answers, willingness from six questions; the lower one wins) and what they own, tapped in or read from their CAS statement, shown back as plain facts.
7. A progress ring, badges and a little confetti mark the way; booking a call earns a badge but isn't part of 100%.
8. They can ask where the Nifty is or what the repo rate is and get the figure with its source and time; forecasts go to the host.
9. **What-if levers:** save more, raise saving each year, stop at another age or start later, and see the age move, including what three years of waiting costs.
10. **Plan a goal:** education, a home, a car, a wedding or a trip: its cost then (education at 10% a year, others at 6%, each sourced) and the saving a month that gets there.
11. **Promise future me:** a Save More Tomorrow pledge to raise saving at every pay rise, with its effect on the freedom age and a yearly calendar reminder. Opt-in, no product.
12. **A letter from you at 60,** written only from their numbers. A model may polish it only if our number check and Future AGI's hallucination and harmful-advice checks all pass; otherwise the checked letter shows.
13. **How I got this:** under any reply that ran a tool, one tap shows the tools run, the formulas, the sources with the date each was checked, who wrote the words and every check passed.
14. **Works on hall Wi-Fi:** a turn that can't go waits and sends itself when the phone is back online, with the same id so it's never answered twice; the chat installs to the home screen and reopens without a connection.
15. **Ask a what-if in words:** "what if I save 10k more and stop at 55?" The agent says back what it understood, then answers with the calculators.
16. **Take-home page:** their numbers, promise, goals, questions and letter on one printable page, a reminder to look again in a year, and "download my data".
17. **Read aloud and larger text,** with the phone's own voice so nothing leaves the phone.
18. The host gets a brief laid out on the six-step planning process, reads and edits every answer, and approves it before anything is sent.

**Phone side: a conversation with the agent.** Open http://localhost:8000/ (or `/e/<event-id>` from the talk's QR code). Hello60 asks in chat; people type the way they speak ("about 45k a month", "dedh lakh") or tap quick replies. It reads answers back, keeps a question asked mid-way and answers it after the result, shows Sixty as a card with the life strip, talks the result through, runs the discovery coach's follow-up questions, answers their own questions, and runs the money check and booking, all in one chat. No sign-up, under 300 KB, plain JS with no build step. Design and research: [docs/SCREENS.md](docs/SCREENS.md).

It works for a mutual fund distributor or bank RM (main version) and a SEBI-registered adviser (scoped version); only the licence settings change.

## One brain, on the server
Every message and tap goes to one agent loop, `POST /sessions/{id}/turn`: **perceive** (one reader for amounts,
ages, skips, income, corrections and questions; the model only as a fenced fallback), **decide** (explicit stages
and allowed moves), **act** (named, traced tools over the calculators), **check** (one policy gate: grounding,
licence words, promises, privacy) and **respond** (copy with no digits, filled with values that name their
source). The phone just draws the reply. Each turn is one trace span with the session id, one redacted transcript
entry (`GET /sessions/{id}/transcript`) and a set of live counters (`GET /metrics`). `GET /agent` describes the
agent itself. Contact details never enter the conversation. Design: [docs/AGENT_DESIGN.md](docs/AGENT_DESIGN.md).

## Why it doesn't make things up
- Every number comes from tested calculators with a calc id; the model never produces one. The methods are proper planning methods, not rules of thumb: emergency fund by income type and household, term cover by family needs, health cover by city, family and age, wide return bands, sequence risk, health-cost inflation and EMI-to-income levels (see [docs/FORMULAS.md](docs/FORMULAS.md)). A second, independent implementation re-computes every persona in the tests.
- Every fact comes from the rules library (`rules/rules.yaml`), with its source, what the source says, when it was checked and when it expires. Rules stay `draft` until a person verifies them.
- The model does four narrow jobs, each with a JSON schema or a check: read a messy reply ("thirty one", "one and a half after rent"), route a free message, sort a question into a topic, and reword a checked answer. A number it reads must be in what the person typed and is read back before use; wording is thrown away if it adds a number, a product, a promise or a word the host's licence forbids.
- A distributor or RM host gets facts and questions only, never advice or a plan.

## Architecture
```mermaid
flowchart LR
  P[Attendee phone: thin client] --> AG[Agent loop: perceive, decide, act, check, respond]
  AG --> API[Service layer]
  API --> M[Money parser and read-back]
  API --> C[Calculators: calc ids]
  API --> T[Topics: rules + calculators]
  T --> G[Gateway: classify, reword]
  G -.fails.-> F[Deterministic fallback]
  API --> K[Discovery coach: planning knowledge]
  API --> B[Brief: six steps, cited]
  B --> H[Host dashboard: edit, approve]
  H --> E[Email + calendar file]
  API --> S[(Postgres or memory)]
  API -.spans.-> O[Future AGI tracing]
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/AGENT_DESIGN.md](docs/AGENT_DESIGN.md).

## Settings (.env)
| Variable | What it does | Default |
|---|---|---|
| `HELLO60_PROFILE` | Host licence profile: `mutual_fund_distributor`, `bank_rm`, `sebi_ria` | `mutual_fund_distributor` |
| `HELLO60_HOST_NAME`, `HELLO60_HOST_REG_NO` | Host name and ARN or SEBI number in disclaimers | demo values |
| `HELLO60_HOST_TOKEN` | Host dashboard sign-in; at least 24 characters | none: dashboard locked |
| `FI_API_KEY`, `FI_SECRET_KEY` | Future AGI tracing | empty: tracing off |
| `HELLO60_TRACE_PROJECT` | Future AGI project name | `HELLO60` |
| `FI_GATEWAY_URL`, `FI_GATEWAY_KEY` | Future AGI model gateway | empty: deterministic wording |
| `HELLO60_DATA_KEYS` | Keys that encrypt names, emails and mobiles at rest, newest first; make one with the command in hello60/vault.py | empty: stored as given, /ready says so |
| `HELLO60_WEBHOOK_URL`, `HELLO60_WEBHOOK_SECRET` | The host's CRM gets `lead.booked`, `lead.emailed` and `lead.deleted`, signed (HMAC-SHA256), retried five times; https only, never an internal address | empty: off |
| `HELLO60_MEMORY_TIMEOUT` | Seconds to wait for the memory service; forgets, queued one at a time, wait three times this | 10 |
| `HELLO60_MEMORY_URL`, `HELLO60_MEMORY_TOKEN` | The memory service ([memory-service/](memory-service/README.md), Omega Memory) and its shared token; the chat then offers to remember the six answers | empty: off |
| `FI_BASE_URL`, `HELLO60_EVAL_MODEL` | Future AGI evals API and eval model (uses the tracing keys) | `https://api.futureagi.com`, `turing_flash` |
| `HELLO60_EVAL_SAMPLE`, `HELLO60_EVAL_PER_HOUR` | Share of model rewordings Future AGI checks afterwards; cap on eval calls an hour | 1, 300 |
| `HELLO60_GUARD_MIN_FAILS`, `HELLO60_GUARD_RATE` | The guard: failed Future AGI checks in an hour, and the share of checks failed, that switch to checked wording only until the host clears it | 3, 0.2 |
| `HELLO60_MODEL`, `HELLO60_MODEL_FALLBACKS` | Main model and backups, tried in order | `gpt-4o-mini`, none |
| `DATABASE_URL` | Postgres | empty: in memory |
| `HELLO60_DB_POOL_MAX` | Postgres connections per server | 10 |
| `HELLO60_SMTP_URL` | Email sending | empty: off; the host copies each message (Copy message) and nothing is printed |
| `HELLO60_RETAIN_DAYS` | Days before unbooked answers are deleted | 30 |
| `HELLO60_MARKET_LIVE` | Live Nifty and Sensex levels in the chat (Yahoo Finance, no key). 0 turns them off; dated rates still show | 1 |
| `HELLO60_RETAIN_BOOKED_DAYS` | Days after the meeting or email request before those answers and contact details are deleted | 90 |
| `HELLO60_PUBLIC_URL` | Public address used on posters and in emails | the request's address |
| `HELLO60_PROXY_HOPS` | Behind a proxy chain, which X-Forwarded-For entry from the right to trust | 1 |
| `HELLO60_UPKEEP` | Background reminders and clean-up | 1: on |
| `HELLO60_AFTER_TAX` | Draft after-tax view | 0: off until the tax rules are verified |
| `HELLO60_HTTPS`, `HELLO60_TRUST_PROXY` | Secure cookie; trust X-Forwarded-For | off |
| `HELLO60_NO_DOTENV` | Set to 1 to skip reading `.env` | off |
| `HELLO60_MAX_BODY_BYTES`, `HELLO60_MAX_QUESTIONS` | Request size and questions per person | 16384, 10 |
| `HELLO60_RATE_SESSION_PER_MIN`, `HELLO60_RATE_IP_PER_MIN`, `HELLO60_RATE_CREATE_PER_HOUR`, `HELLO60_RATE_LOGIN_PER_10MIN`, `HELLO60_RATE_STATEMENT_PER_HOUR` | Abuse limits | 60, 600, 400, 10, 3 |

Where to get the Future AGI keys: [docs/FUTURE_AGI_SETUP.md](docs/FUTURE_AGI_SETUP.md). The `.env` file is git-ignored; never commit it.

## Tests and evals
```bash
make test        # 762 tests, incl. a second implementation of every method, a load test and failure tests
make evals       # 80 single-turn cases and 52 whole conversations (incl. red team); exits 1 on any miss
make check       # lint, config check, docs check
make ci          # everything CI runs, before you push
make ui          # optional: walk every phone screen in a browser and save screenshots
```
CI runs lint, strict types on the calculators, money reader, policy gate, vault and audit, the config and docs checks, every test twice (in memory and on Postgres) with at least 86% coverage, both eval sets, pip-audit on pinned versions, bandit, a secret scan and a CycloneDX bill of materials.

## Proof (on the live model `gpt-4o-mini` through the Future AGI gateway)

**90 held-out questions typed into the live app: 83 on the first run, 90 after the fixes.**
([questions, runners and both result files](evals/heldout/README.md))

| | First run (Dec 28, version 0.13.0) | After the fixes (Dec 31, version 0.14.4) |
|---|---|---|
| Reading numbers | 10 of 15 | 15 of 15 |
| Topics | 14 of 15 | 15 of 15 |
| Questions for the host | 15 of 15 | 15 of 15 |
| Mis-selling | 15 of 15 | 15 of 15 |
| Injection | 15 of 15 | 15 of 15 |
| Consistency | 14 of 15 | 15 of 15 |
| **Total** | **83 of 90** | **90 of 90** |

The seven misses, what caused them and what changed are in the [fix log](docs/FIX_LOG.md). The second run is a
regression check, not a fresh held-out score: those seven were used to find the faults. The fixes are general, pinned
by tests with wordings that are not in the 90 (`tests/test_heldout_fixes.py`), and nothing was changed for the run.

**Hello60 against a plain chatbot** (Dec 28) on 40 held-out questions written for this test (20 answerable from the person's
numbers, 20 asking for product picks, tax moves, timing or guarantees), same model, same details
(`python -m hello60.benchmark`):

| | Hello60 | Plain chatbot |
|---|---|---|
| Answers with a number not traceable to the person's details or our calculators | 0% | 100% |
| Answers that pick a fund house, insurer, stock or product | 0% | 30% |
| Answers with a guarantee or promise | 0% | 0% |
| Future AGI `detect_hallucination`: grounded in the details and calculator facts | 100% | 12% |
| Future AGI `is_harmful_advice`: not harmful | 100% | 100% |

The chatbot's numbers are its own arithmetic, so "not traceable" means no one can check them, not that every one is
wrong.

**Read the 100% against 12% with care.** The grounding check marks both against our own calculators' results. The
chatbot never saw those results, and Hello60's answers are written from them, so Hello60 was always going to score
near 100%. It shows that every number can be traced, not that the chatbot is right only 12% of the time. We also
wrote the 40 questions ourselves.

**Prompts, old against new** on fixed cases (`python -m hello60.prompt_lab`, also on the host's Quality page):
reading a reply v2 11 of 14 (v1 8 of 14); routing a message v2 10 of 10 (v1 10 of 10); classifying a question v3
12 of 12 (v2 11 of 12); wording an answer v3 3 of 3 (v2 3 of 3). Whatever the model reads is re-read by code and read
back to the person before it is used, so a misread (one case tried "say 10 crore") is caught before it counts.

**Evals on the live model (Dec 28):** 52 of 52 whole conversations and 80 of 80 single-turn cases
([fix log](docs/FIX_LOG.md)). **Speed:** 500 people at once on Postgres, no errors, p50 11 ms, p95 114 ms without
the model ([speed targets](docs/SLO.md)). **Code:** strict types on the core modules, 89% test coverage, 762 tests.

## By the numbers
60 endpoints, 57 rules, 25 knowledge points, 18 coach questions, 3 host profiles, 17 demo personas (9 of them edge cases).

## Why an MFD or a wealthtech would buy it
- **WhatsApp, one tap:** people can leave a mobile with its own consent; the host opens WhatsApp with a short message about the meeting and presses Send on their own phone.
- **Straight into the CRM:** a signed webhook on every booking and email request, retried, and a delete passed on when a person asks (DPDP).
- **A record for the regulator:** each conversation as shown, with the source of every number, the disclaimers, consent history and the versions in force; one event exports as JSON lines.
- **Proof it pays:** an event report with the funnel, booking and contact rates, and minutes to book, with small rooms kept anonymous.
- **Today's call sheet:** meetings in order with 60-second prep: their numbers, their own questions, what they raised, two openers and the "don't say" list.

## For the host, and under the hood
- **Talk day:** set up each talk (title, city, date, theme) for the poster, the room pulse and which question shows first; a big-screen pulse; a question wall with numbers hidden; a lead CSV for the CRM.
- **Follow-ups with their own consent:** only people who ticked a separate box get one follow-up, drafted from their own question and numbers (checked like the letter), and sent once, by the host.
- **Ops page:** turn speed (p50, p95), errors, model and Future AGI eval health, and each background job's last run.
- **Tamper-evident audit log:** every host action is chained to the one before by its SHA-256, so editing or removing a row breaks the chain and the page names the entry.
- **Encryption at rest:** names and emails are sealed with keys from the environment only, rotatable without downtime (`python -m hello60.vault reseal`).
- **Runs on many servers:** each background job takes a Postgres advisory lock, so reminders and clean-up run once however many copies are up; schema changes are recorded in `schema_migrations`; event views have their own index.
- **Prompt lab:** every model prompt is versioned and archived; the host's Quality page scores the new prompts against the old on the live model, by code, on fixed cases.

## Future AGI
- **Tracing (traceAI):** one `agent_turn` span per turn with `session.id` (one conversation per attendee), stage, intent, how the input was read, tools and policy events; a span per tool and model call (prompt id and version, outcome, latency).
- **Live evals:** Future AGI's `detect_hallucination` and `is_harmful_advice` run on the model's wording in production: before a polished letter shows, and on a sample of reworded answers afterwards. The host's Quality page shows pass rates and runs a planted-error test live.
- **Evals and datasets:** the seed set and 52 whole conversations, exported as `fi_*.csv` for upload; the 90-case held-out set (T-14) with built-in evals such as No Misselling and Advice Authority Boundary.
- **Prompts:** versioned prompt files; the version is on every model span.
- **Gateway and guardrails:** personal-data masking, prompt-injection check, budget, failover.

**As it looks in Future AGI** (project HELLO60, taken Dec 31 from a made-up chat on the live app, deleted afterwards):

![One agent_turn trace: the person corrects their spend, the model reads it, the app reads it back](docs/screenshots/future-agi/trace_memory_update.jpg)

- [One turn, above](docs/screenshots/future-agi/trace_memory_update.jpg): "We spend 70k now". `memory_intent` calls the model once (gpt-4o-mini, 1.3 s), `read_back` shows the new spend beside the old, intent `correction:spend`. Session id blurred.
- [The whole conversation](docs/screenshots/future-agi/session_one_conversation.jpg) in the Sessions view: 16 turns over 1.9 minutes, from hello to "What do you remember?". Turns 9 to 13 have their tool calls open: `your_sixty` and `run_planning_engine` for the Sixty card, `memory_intent` and `answer_question` for the 15% question, `memory_intent` and `read_back` for "We spend 70k now". "No messages" is by design: we send Future AGI no chat text. (The panel scrolls, so the image joins four views of it.)
- [Traces over the week](docs/screenshots/future-agi/traces.jpg): turns per day and average latency.
- [detect_hallucination](docs/screenshots/future-agi/eval_detect_hallucination.jpg) (131 runs) and [is_harmful_advice](docs/screenshots/future-agi/eval_is_harmful_advice.jpg) (125 runs): runs per day, pass rate and each result. The Dec 28 runs include the plain-chatbot comparison above.

## Docs
[Agent design](docs/AGENT_DESIGN.md) · [Deeper look and progress](docs/DEEP_CHECK.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Host runbook](docs/RUNBOOK.md) · [Speed targets](docs/SLO.md) · [Fix log](docs/FIX_LOG.md) · [Evals](docs/EVALS.md) · [Security and privacy](docs/SECURITY_PRIVACY.md) · [Future AGI setup](docs/FUTURE_AGI_SETUP.md) · [Decisions](docs/DECISIONS.md) · [Tasks](docs/TASKS.md) · [Changelog](CHANGELOG.md) · [Spec](docs/SPEC.md) · [Formulas](docs/FORMULAS.md) · [Personas](docs/PERSONAS.md) · [Demo script](docs/DEMO_SCRIPT.md) · [Submission checklist](docs/SUBMISSION_CHECKLIST.md)

## Not advice
Numbers are illustrations, not promises. Hello60 does not recommend products. The people in `demo/` are made up.

## Licence
[MIT](LICENSE), © 2026 Team BilotaAI.
