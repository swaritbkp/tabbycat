# Security and privacy

- **Data minimisation:** five money answers, an optional money check and, only if they choose, a name and email. No PAN, Aadhaar, phone or account numbers are asked; if typed, they are masked before any model call (`guard.redact_pii`).
- **Separation:** personal data only in `contacts`; everything else keyed by a random session id (`secrets.token_urlsafe`).
- **Traces and evals:** session id, ages and amounts only. Gateway guardrail masks personal data as a second line.
- **Consent (DPDP Act 2023 and Rules 2025):** plain notice in English, one purpose per consent (meeting, or answer by email), logged in `consent_log`; withdrawal and delete through `DELETE /sessions/{id}`.
- **Retention:** 90 days for people who do not become clients; for clients, the host's own record-keeping rules apply (for a SEBI adviser, 5 years under the IA Regulations).
- **Hosting:** in India for the live link where the hosting provider allows.
- **Access:** host dashboard behind a token compared in constant time; HttpOnly, SameSite=Strict cookie (Secure with `HELLO60_HTTPS=1`); 10 sign-in tries per 10 minutes. Per-host accounts after the hackathon.
- **Abuse:** limits below; prompt-injection check before routing; coach answers that read like instructions are stored as removed.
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
| Malformed JSON | - | - | 400 |

Counters are per server, in memory. Set HELLO60_TRUST_PROXY=1 only behind your own proxy, so the real client IP is read from X-Forwarded-For. The host token is compared in constant time.
