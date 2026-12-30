# Security and privacy

- **Data minimisation:** five money answers, an optional money check and, only if they choose, a name and email. No PAN, Aadhaar, phone or account numbers are asked; if typed, they are masked before any model call (`guard.redact_pii`).
- **Separation:** personal data only in `contacts`; everything else keyed by a random session id (`secrets.token_urlsafe`).
- **Traces and evals:** session id, ages and amounts only. Gateway guardrail masks personal data as a second line.
- **Consent (DPDP Act 2023 and Rules 2025):** plain notice in English, one purpose per consent (meeting, or answer by email), logged in `consent_log`; withdrawal and delete through `DELETE /sessions/{id}`.
- **Retention:** 90 days for people who do not become clients; for clients, the host's own record-keeping rules apply (for a SEBI adviser, 5 years under the IA Regulations).
- **Hosting:** in India for the live link where the hosting provider allows.
- **Access:** host dashboard behind a token compared in constant time; HttpOnly, SameSite=Strict cookie (Secure with `HELLO60_HTTPS=1`); 10 sign-in tries per 10 minutes. Per-host accounts after the hackathon.
- **Abuse:** limits below; prompt-injection check before routing; coach answers that read like instructions are stored as removed.
- **Calendar files:** never carry the session id (it opens the answers and the delete); each event's id is a keyed hash of it (HMAC-SHA256 with the host token), stable per booking (`test_no_calendar_file_carries_the_session_id`).
- **Email off:** nothing is printed; the host copies each approved message, so no address or message text reaches the server log (`test_email_off_never_prints_the_address_or_the_message`).
- **Logs:** one JSON line per request with request id, route, status and time; session ids only as a short hash; no names, emails, phone numbers, bodies or answer text (tested).
- **Errors:** a 500 returns a request id and no internal detail.
- **Secrets:** `.env` only, git-ignored and not loaded under tests; never in code, traces or chat. CI scans for committed keys.
- **Supply chain:** exact versions in `requirements.lock`; CI runs pip-audit on them and bandit on the code.

## Phone screens
- Content Security Policy: scripts, styles, fonts and requests from the same site only; no inline scripts or style attributes (layout values are set through the DOM); no framing. Also `nosniff` and `no-referrer`.
- The boot data is JSON inside a non-executing script tag, with `<` escaped, so a host name cannot break out of it (tested).
- No sign-up. Answers stay in the browser tab's session storage and the server session; "Delete my answers" calls the delete endpoint and clears the tab.
- Name and email are asked only to book or to receive numbers by email, with the consent text above the button.

## Abuse limits (T-12, `hello60/limits.py`)
| Limit | Default | Env override | Answer |
|---|---|---|---|
| Request body | 16 KB | HELLO60_MAX_BODY_BYTES | 413 |
| Money answers, topic hint | 40 characters | - | 422 |
| Question text | 500 characters | - | 422 |
| Requests per session | 60 a minute | HELLO60_RATE_SESSION_PER_MIN | 429 + Retry-After |
| Requests per IP | 600 a minute (a venue shares one Wi-Fi) | HELLO60_RATE_IP_PER_MIN | 429 |
| New sessions per IP | 400 an hour | HELLO60_RATE_CREATE_PER_HOUR | 429 |
| Questions per session | 10 (the host takes the rest in person) | HELLO60_MAX_QUESTIONS | 429 |
| Host sign-in tries per IP | 10 per 10 minutes | HELLO60_RATE_LOGIN_PER_10MIN | 429 |
| CAS statement uploads per session | 3 an hour; 5 MB, 40 pages, 20 seconds | HELLO60_RATE_STATEMENT_PER_HOUR | 429, 413, plain message |
| Malformed JSON | - | - | 400 |

Counters are per server, in memory. Set HELLO60_TRUST_PROXY=1 only behind your own proxy, so the real client IP is read from X-Forwarded-For. The host token is compared in constant time.

## Contact details and the conversation (0.9)
Names and emails are typed only into the contact card. The card posts them with one agent turn; they go straight to
the `contacts` table with the consent record, in the same transaction as the slot and the brief. They are never
written to the transcript, the logs, a trace or a model prompt, and the form is replaced by "Sent to Neha" once it
goes. An email or phone number typed into the chat itself is redacted before it is stored and never echoed back.
Every agent reply passes a privacy check that redacts any email, phone, PAN or Aadhaar number. `/metrics` needs the
host token. Saves use an optimistic lock, so a stale write raises instead of overwriting.

## What is masked, and where (0.9.1)
`guard.redact_pii` masks email addresses, UPI ids, PAN, Aadhaar, card numbers, bank account numbers, IFSC codes,
Indian phone numbers, passport and voter ID numbers. Amounts, ages and lakh or crore figures are left alone. It runs
on every piece of text a person types before it is stored (questions, coach answers, the money check, held
questions, the transcript, including the value of any tap), before any model call, and on every reply the agent
sends. Tool spans record only the tool's name, outcome and session id, never arguments or results, so a booking's
name and email can't reach a trace. Logs carry no message text. Names and emails given on the contact card go
only to the contacts table. Names typed into free text are not masked automatically; they reach only the host's
brief, which the host sees anyway.

## Memory (Omega Memory, 0.14): threat model and controls

| Threat | Control | Test |
|---|---|---|
| Someone reads another person's answers | Random 128-bit person ids; every read goes through Omega's tenant gate as that owner; a code maps to one owner | `test_one_person_never_sees_another_persons_facts`, `back-stranger-isolation` |
| Guessing a return code | 20 letters (about 90 bits); five wrong tries per chat per 15 minutes; past 60 wrong a minute overall, wrong codes are refused but a right one gets through (no lock-out of everyone); codes expire after 30 days | `test_wrong_codes_are_limited`, service `wrong tries` tests |
| A code leaks through logs or traces | Stored only as a hash; scrubbed from the transcript, the reply cache and tapped values; spans carry only the step and outcome; a return link's code is read and wiped from the address bar before anything else | `test_the_code_is_never_kept_in_the_transcript`, service log test |
| A code reaches the AI model | A message with a code is never sorted by the model, and a code typed in a running chat gets "open a new chat"; every model call and Future AGI eval input scrubs codes as a second guard | `test_a_code_is_never_sent_to_the_memory_model`, `test_the_model_call_itself_scrubs_codes` |
| "Delete my answers" leaves the memory | The delete erases the person's Omega Memory first; if the service is down nothing is deleted and they are told to try again | `test_delete_my_answers_erases_the_memory_too`, `test_delete_with_the_memory_service_down_is_honest_and_can_be_retried` |
| Personal details reach memory | The service takes five whole numbers and nothing else; Omega's write gate masks personal data on top | `never takes a name, email or phone` |
| Stored answers read from disk | Omega's sealed file store (AES-256-GCM); the service refuses to start without a key | `facts are sealed on disk` |
| A question erases memory | Every forget is asked first, naming what goes, and erased only on a yes; without the model only a plain request counts | `test_an_ordinary_question_never_erases_memory`, `not-a-forget-*` evals |
| A forget that isn't | `verifiablyDeleteMemory` (record, links, the store's log) re-checked; a receipt with no content; a sweep erases people whose code ran out | `forgetting one fact erases it verifiably`, `receipt` and `sweep` tests |
| Anyone calls the service | Shared token, constant-time compare; meant for a private network only | `every other call needs the app's token` |
| Flooding the store | 120 new people a minute, 8 KB bodies | `new people a minute have a ceiling` |

## Security review (Dec 28, 2026): threat model and controls

Scored against what a security reviewer would check before a public launch. Before this pass: 8 of 10. After: 10
of 10 for the code and pipeline; what remains is operational (a real host token, an SMTP account, a licensed rule
check) and is listed at the end.

| Threat (STRIDE) | Where | Control | Test |
|---|---|---|---|
| Spoofing the host | Dashboard, host API | Token of at least 24 characters or the host side stays locked; constant-time compare; signed 12-hour cookie, HttpOnly, SameSite=Strict, Secure behind HTTPS; 10 sign-in tries per 10 minutes; sign-out | `test_security.py`, `test_dashboard.py`, `test_limits.py` |
| Cross-site forms | Host forms | Origin or Referer must be this site (second lock after SameSite); bearer-token API exempt | `test_host_forms_from_another_site_are_refused` |
| Script injection | Phone page, host pages | Phone: CSP `script-src 'self'`, no inline script, text drawn with escaping; host pages: CSP with no scripts at all, every value HTML-escaped | `test_security_headers_on_every_response`, `test_host_pages_allow_no_scripts` |
| Clickjacking, sniffing, leaks | Every response | `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy: no-referrer`, COOP and CORP same-origin, HSTS behind HTTPS, `no-store` on anything personal | header tests |
| Tampering with answers | Sessions | Optimistic lock; booking in one transaction; stale or forged taps answered with current buttons; tap values checked against what was offered | `test_agent.py`, conversation evals rt-08 |
| Prompt injection | Agent, model | Never read as an answer at any stage; text fenced in tags; model output in a JSON schema; numbers must come from tools; policy gate on every reply | `test_agent.py`, red-team evals |
| Repudiation | Consent, deletion | Consent log (purpose, action, time, no personal data); every turn in a redacted transcript with tools and policy events | `test_rules.py`, `test_agent.py` |
| Information disclosure | Logs, traces, errors, model | PII masked before storing, logging or any model call; tool spans record no arguments; validation errors never echo input; unknown errors return only a request id; no secrets in `/ready` or `/agent` | `test_security.py`, `test_agent.py` |
| Personal data kept too long | Store | Unbooked answers deleted after 30 days; booked or emailed ones 90 days after the meeting or request; DPDP delete at any time | `test_served_purpose_data_is_deleted_after_the_retention_window`, `test_upkeep.py` |
| Denial of service | API | 16 KB body cap; 600 requests a minute per address, 60 per session, 400 new sessions an hour per address; 10 questions and 20 model calls per person; circuit breaker; regular expressions bounded and tested on hostile input | `test_limits.py`, `test_regular_expressions_stay_fast_on_hostile_input` |
| Rate-limit evasion | Proxy headers | Uvicorn trusts no proxy headers; the app takes the right-most `X-Forwarded-For` entry (the proxy's), only with `HELLO60_TRUST_PROXY=1` | `test_client_address_is_the_proxys_not_the_clients` |
| Elevation via email | Follow-up email | Verified TLS (certificate and host name) before login; SMTPS supported; line breaks refused in address and subject | `test_email_uses_verified_tls_and_refuses_header_injection` |
| Statement upload (0.10) | `POST /sessions/{id}/statement` | Only while its card is open and after a consent tick; `%PDF-` check, 5 MB, 40 pages, 20 seconds in a worker thread; read in memory with casparser (pypdfium2), never written to disk; password never logged, stored, echoed, cached by the idempotency layer or put in the transcript; only scheme names, categories, plan types, values and the date kept; scheme names cleaned of long digit runs and labels, escaped on screen, never sent to a model; a forged `cas_read` tap does nothing | `test_deep.py` (real reader on generated and locked PDFs, limits, transcript) |
| Model changes a number's meaning | Answer wording | The number guard proves no new numbers, not that they keep their meaning ("Your goal was to stop at 55" became "you're 55 now"). Any answer with the person's numbers now goes out exactly as the calculator wrote it; the model words only answers with none | `test_answers_with_personal_numbers_are_never_reworded`, eval `conv-fix-when-stop`, docs/FIX_LOG.md #1 |
| Regulatory overreach | Distributor and RM hosts | Risk profile and statement upload read as portfolio advice under AMFI rules: off unless the host profile is a SEBI-registered adviser; the upload endpoint refuses with 403 | `test_deeper_look_is_off_for_distributors_and_rms`, `test_distributor_menu_has_no_deeper_look_and_progress_can_reach_full`, eval `conv-fix-deep-off` |
| Contact data stolen from the database | Postgres | Contacts sealed with Fernet (MultiFernet, `enc:v1:` prefix) when `HELLO60_DATA_KEYS` is set; key rotation by `python -m hello60.vault reseal`; `/ready` says when it is off | `test_seal_open_and_rotate`, `test_contacts_are_sealed_in_storage` |
| Host actions denied or altered | Audit log | Append-only, hash-chained log of sign-in, export, follow-up, brief send and quality tests; an edited row breaks the chain and `/host/audit` shows where | `test_audit_chain_verifies_and_catches_an_edit`, `test_host_actions_are_audited_and_page_shows_the_chain` |
| Spreadsheet formula injection | Leads export | Cells starting with `=`, `+`, `-`, `@` or a tab are escaped; contacts only with consent | `test_csv_escapes_formulas_and_shows_contacts_only_with_consent` |
| Two servers doing the same job twice | Reminders, clean-up | Background jobs take a Postgres advisory lock, so one runner does each job; schema changes under an advisory lock | `test_upkeep.py`, `test_pgstore.py` |
| Server-side request forgery | CRM webhook | Only https; the host name must resolve to public addresses (private, loopback, link-local, reserved refused at send time); no redirects followed; 5-second timeout | `test_internal_and_plain_http_targets_are_refused` |
| Forged or replayed CRM calls | CRM webhook | HMAC-SHA256 over the timestamp and body; receivers reject a timestamp older than five minutes | `test_signature_verifies_and_stops_replays` |
| A deleted person lingering in the CRM | CRM webhook | A DPDP delete drops everything queued for that person and sends `lead.deleted` with the session id alone; payloads are built at send time, so nothing deleted is ever sent | `test_delete_drops_the_queue_and_tells_the_crm_with_the_id_only` |
| Mobile number misuse | WhatsApp hand-off | Kept only with its own unticked box; sealed like the email; never in the chat, transcript, record, CRM payload or logs; the host's link is audited and its message carries no amounts | `test_mobile_kept_only_with_its_own_box_and_sealed`, `test_whatsapp_link_is_audited_and_has_no_money` |
| Supply chain | Build | Every dependency pinned with hashes (`--require-hashes`); base image pinned by digest; GitHub Actions pinned by commit; pip-audit, bandit, a secret scan and a CycloneDX bill of materials in CI; image runs as a non-root user | CI `security` and `image` jobs |

Operational items for launch: set a long random `HELLO60_HOST_TOKEN` (24+ characters) in Railway; set
`HELLO60_PUBLIC_URL`; add an SMTP account (`smtps://` preferred); rotate the host token after the event.
