# API (FastAPI; OpenAPI at /docs when running)

| Method and path | Body | Returns | Notes |
|---|---|---|---|
| GET /health | - | `{ok}` | |
| GET /disclosures | - | profile, host, label, disclaimer lines, consent text, check name, list labels | Shown on every screen |
| GET /explain/{calc_id} | - | plain-words text for the "explain this number" tap | SIXTY_A, SIXTY_B, FREEDOM, GAP, IDLE, COVER, SPEND_AT_STOP, SAVINGS_ALONE |
| POST /sessions/demo/{persona_id} | - | session_id, persona, their question | Preloaded made-up persona (demo/personas.json); answers already confirmed |
| GET /slots | - | slot_minutes, nearest free slots (IST, ISO) | From config/host_availability.yaml; 2-hour lead, 48-hour horizon |
| GET /sessions/{id}/booking.ics | - | calendar file | After booking; also attached to the approved-answer email |
| POST /sessions?event_id= | - | `{session_id}` | Random id; consent time recorded |
| POST /sessions/{id}/answers | age, monthly_spend, monthly_spend_period, monthly_saving, monthly_saving_period, savings_so_far, stop_age, equity_chip? | read_back lines, all_clear | Money as typed ("1.5L"); periods "month" or "year"; an ambiguous number (like "1.5") blocks /confirm until re-entered with a unit |
| POST /sessions/{id}/confirm | - | sixty_a, sixty_b (low, mid, high, calc_id), freedom_earliest, freedom_latest, freedom_mid, caveat | 409 if answers missing |
| POST /sessions/{id}/question | text, topic_hint? | topic or null, general, yours, host part, classifier used | Repeatable; saved for the brief |
| POST /sessions/{id}/second-look | liquid_cash, emis, loans_outstanding, term_cover, health_own, health_employer, dependants | items: list (keep, review, ask), text, cites | Labels from the host profile; unreadable or ambiguous amounts return 422 |
| POST /sessions/{id}/booking | slot_iso, mode, name, email, consent | booked, brief_id | Consent required; slot must come from /slots; 409 if taken |
| POST /sessions/{id}/email | email, consent | saved, brief_id | Answer without booking |
| DELETE /sessions/{id} | - | deleted | DPDP delete |
| GET /host/briefs?status= | - | briefs | Bearer token |
| POST /host/briefs/{id}/approve | answer_text?, send_anyway? (JSON) | status, email | Edited answers are checked (422 with warnings); 409 if already approved or sent |
| GET /host | - | host dashboard (HTML) | Sign in with the host token; cookie is HttpOnly and SameSite=Strict |
| POST /host/briefs/{id}/send | answer_text, confirm? | redirect | Warns if the edited answer adds a number or a forbidden word; "Send anyway" to override |
| GET /sessions/{id}/next-question | - | done, turn, max_turns, reflect, question_id, area, kind, text | Discovery coach: one open question at a time, at most 3; 409 before answers are confirmed |
| POST /sessions/{id}/discovery | question_id, answer?, skip? | the next question | Only the current question; answers go only to the host brief, PII redacted |
