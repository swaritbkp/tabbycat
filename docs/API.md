# API

FastAPI; interactive docs at `/docs` when running. Every response carries `X-Request-ID`. Any POST may send an
`Idempotency-Key` header (up to 64 characters): a retry with the same key and body gets the first answer back
with `Idempotent-Replay: true`; the same key with a different body is refused with 422.

Errors: 400 malformed JSON · 404 unknown session or brief · 409 wrong order (for example, asking before answers are
confirmed) · 413 body too large · 422 invalid input · 429 rate limit (with `Retry-After`) · 503 storage busy
(with `Retry-After`) · 500 with a `request_id` and no internal detail.

## Operations
| Method and path | Body | Returns | Notes |
|---|---|---|---|
| GET /health | - | `{ok}` | Liveness |
| GET /ready | - | ready, checks (config, storage), degraded parts, store, knowledge_version | 503 if config or storage fails; a missing model key or tracing shows as degraded, not down |
| GET /disclosures | - | profile, host, label, disclaimer lines, consent text, check name, list labels | Shown on every screen |
| GET /explain/{calc_id} | - | plain-words text for "explain this number" | SIXTY_A, SIXTY_B, FREEDOM, GAP, IDLE, COVER, SPEND_AT_STOP, SAVINGS_ALONE |
| GET /slots | - | slot_minutes, nearest free slots (IST, ISO) | From config/host_availability.yaml; 2-hour lead, 120-hour horizon |

## The agent (what the phone uses)
| Method and path | Body | Returns | Notes |
|---|---|---|---|
| POST /sessions/{id}/statement | multipart: file (PDF, 5 MB), password? (64), turn? | the agent's turn after reading it (same shape as /turn) | The optional CAS statement (CAMS, KFintech, NSDL, CDSL), only while its card is open. Read once in memory (40 pages, 20 seconds); keeps scheme names, categories, plan types, values and the date; drops PAN, name, contacts, folios, nominees, transactions, the file and the password. Three a session an hour; never logged or replayed |
| POST /sessions/{id}/turn | text? or action + value?, contact? (contact card only), turn?, turn_id? | turn, stage, messages (say, card, me; with origin and sources), chips (quick replies), input (kind and placeholder), progress (ring %, steps, badges, badges earned this turn, confetti, next step) | One turn of the agent loop: perceive, decide, act (tools), check (policy gate), respond. A repeated turn_id gets the first reply; a tap from an earlier turn gets the current buttons; contact details are never written to the transcript |
| GET /sessions/{id}/memory/export | - | a JSON download: verified, violations and an Omega Memory portable bundle | What Omega Memory keeps for this person (answer records only, never the code or device hash); anyone can verify it offline. 404 if nothing is remembered |
| GET /sessions/{id}/transcript | - | agent_version, stage, assumptions and knowledge versions, turns (redacted text, intent, how it was read, tools, model calls, policy events, timing) | The conversation as the server saw it; no names or emails |
| GET /market | - | market facts the agent can quote: Nifty and Sensex level and change (Yahoo Finance, may be delayed up to 15 minutes; cached five minutes) and dated rates (repo, CPI, PPF, EPF, SBI FD, 10-year bond, Nifty long-run return), each with source and time. Facts only, never used in projections | No personal data |
| GET /agent | - | agent card: loop, stages and moves, tools, policy checks, prompt ids and versions, model jobs and limits | No personal data |
| GET /metrics | - | Prometheus text: turns, stages reached, tool calls, policy events, model outcomes, stale taps, replays, bookings, errors, turn latency | `Authorization: Bearer <HELLO60_HOST_TOKEN>` |

The step endpoints below stay for integrations and tests; the agent's tools call the same service functions.

## Attendee
| Method and path | Body | Returns | Notes |
|---|---|---|---|
| POST /sessions?event_id= | - | `{session_id}` | Random id; consent time recorded |
| POST /sessions/demo/{persona_id} | - | session_id, persona, their question | Made-up persona from demo/personas.json; answers already confirmed |
| POST /sessions/{id}/answers | age, monthly_spend, monthly_spend_period, monthly_saving, monthly_saving_period, savings_so_far, stop_age, equity_chip? | read_back lines, all_clear | Money as typed ("1.5L"); an ambiguous number like "1.5" blocks /confirm until re-entered |
| POST /sessions/{id}/confirm | - | sixty_a, sixty_b, freedom range, freedom range with a 10% yearly step-up, stop_age, gap_today and extra_monthly for the stop age, caveat | 409 if answers are missing or unconfirmed |
| POST /sessions/{id}/question | text, topic_hint? | topic or null, general, yours, host part, classifier | Up to 10 per person; saved for the brief |
| GET /sessions/{id}/next-question | - | done, turn, max_turns, reflect, question_id, area, kind, text | Discovery coach: one open question at a time, at most 3 |
| POST /sessions/{id}/discovery | question_id, answer?, skip? | the next question | Only the current question; answers go only to the host's brief, PII redacted |
| POST /sessions/{id}/second-look | all optional: liquid_cash, emis, loans_outstanding, term_cover, health_own, health_employer, dependants, monthly_income, household, income_type, city, youngest_dependant_age, spouse_income, retirement_savings, child_costs, emi_end_age, nri_returned | items (keep, review, ask) with cites | Left out, empty, "skip" or "no idea" stays unknown and is said as unknown (never assumed); "0" or "nothing" is zero; 422 on unreadable amounts or impossible combinations (retirement savings above savings, child costs or EMIs above spend, single parent with no dependants) |
| POST /sessions/{id}/booking | slot_iso, mode, name, email, consent | booked, brief_id | Slot must come from /slots; 409 if taken |
| GET /sessions/{id}/booking.ics | - | calendar file | After booking |
| POST /sessions/{id}/whatif | extra (0 to 10 lakh), step_up (0 to 0.15), stop_age?, delay (0 to 10) | freedom range, Sixty range, share of the money needed, cost of waiting three years | The what-if levers; read only, after Sixty (calc ids WHATIF, DELAY) |
| GET /sessions/{id}/promise.ics | - | yearly calendar reminder | After a promise to future me (R-SAVE-MORE-TOMORROW) |
| GET /sessions/{id}/summary | - | printable take-home page | After Sixty; no contact details; no-store, noindex, strict CSP |
| GET /sessions/{id}/checkup.ics | - | calendar reminder a year on | To look at the numbers again |
| GET /sessions/{id}/export | - | everything held about them, as JSON | DPDP right to access; email masked |
| POST /sessions/{id}/email | email, consent | saved, brief_id | Answer by email without booking |
| DELETE /sessions/{id} | - | deleted | Deletes the person's data and frees their slot (DPDP) |

## Host
| Method and path | Body | Returns | Notes |
|---|---|---|---|
| GET /host/briefs?status= | - | briefs | `Authorization: Bearer <HELLO60_HOST_TOKEN>` |
| POST /host/briefs/{id}/approve | answer_text?, send_anyway? (JSON) | status, email | Edited answers are checked (422 with warnings); 409 if already approved or sent |
| GET /host | - | dashboard (HTML): event funnel, briefs in call-first order with reasons | Sign-in page if not signed in |
| GET /host/poster | event_id | redirect to that event's poster | Signed in; letters, numbers, - and _ |
| GET /host/poster/{id} | - | printable A4 poster with the event's QR code and link | Signed in |
| GET /host/pulse/{id} | - | big-screen room pulse, refreshes every 10 seconds | Signed in; counts only, spread and topics once 5 people answered |
| GET /host/pulse/{id}.json | - | the same counts as JSON | Signed in |
| GET /host/wall/{id} | - | questions sent for the host, numbers and emails masked, refreshes every 15 seconds | Signed in |
| GET /host/leads.csv | - | one row per brief for a CRM | Signed in; contacts only where given with consent; formula cells escaped |
| GET /host/quality | - | Future AGI eval pass rates and latest results | Signed in |
| POST /host/quality/guard/clear | - | clears the guard, then back to the Quality page | Signed in; audited. The guard switches to checked wording on its own when Future AGI fails the model's wording too often in an hour |
| POST /host/quality/test | - | runs the planted-error test, then back to the Quality page | Signed in |
| POST /host/quality/prompts | - | starts the prompt lab: new prompts against the old on the live model | Signed in; scored by code |
| POST /host/events | event_id, title, city?, starts_on?, theme? | back to the dashboard | Signed in; drives the poster, pulse and question order |
| GET /host/ops | - | speed, errors, model and eval health, background jobs | Signed in; counts and timings only |
| GET /host/audit | - | the audit log with its chain check | Signed in |
| GET /host/audit.json | - | the chain check as JSON | Signed in |
| GET /host/followups | - | people who ticked the follow-up box, with drafts | Signed in |
| POST /host/followups/{id}/draft | - | drafts one follow-up (checked like the letter) | Signed in; only with its own consent |
| POST /host/followups/{id}/send | text | sends it once, after the number check | Signed in; marks the consent used |
| GET /host/today | - | today's and tomorrow's meetings in India time, each with 60-second prep | Signed in; audited |
| GET /host/wa/{id} | - | opens WhatsApp on the host's phone with a short message about the meeting | Signed in; only with the person's WhatsApp consent; no amounts in the message; audited |
| GET /host/record/{id} | - | compliance record: what was shown, the source of every number, disclaimers, consent, versions | Signed in; no contact details; audited |
| GET /host/record/{id}.json | - | the same record as JSON | Signed in; audited |
| GET /host/records/{id}.jsonl | - | every compliance record for one event, one per line | Signed in; audited |
| GET /host/report | - | all events: joined, finished, booked, booking and contact rates | Signed in |
| GET /host/report/{id} | - | one event's report, each rate defined | Signed in; spread and topics only for 5 or more |
| POST /host/logout | - | redirect | Clears the host cookie |
| POST /host/login | token (form) | redirect | Sets an HttpOnly, SameSite=Strict cookie for 12 hours; 10 tries per 10 minutes |
| POST /host/briefs/{id}/send | answer_text, confirm? (form) | redirect, a warning page, or the message to copy (email off) | Warns on new numbers or forbidden words; tick "Send anyway" (or "Copy anyway") to override |
| GET /host/briefs/{id}/message | - | the approved message to copy | Email off: "Show message again" on an approved brief; changes nothing; 404 unless approved |
