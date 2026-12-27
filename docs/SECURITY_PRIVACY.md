# Security and privacy

- **Data minimisation:** five money answers, an optional money check and, only if they choose, a name and email. No PAN, Aadhaar, phone or account numbers are asked; if typed, they are masked before any model call (`guard.redact_pii`).
- **Separation:** personal data only in `contacts`; everything else keyed by a random session id (`secrets.token_urlsafe`).
- **Traces and evals:** session id, ages and amounts only. Gateway guardrail masks personal data as a second line.
- **Consent (DPDP Act 2023 and Rules 2025):** plain notice in English, one purpose per consent (meeting, or answer by email), logged in `consent_log`; withdrawal and delete through `DELETE /sessions/{id}`.
- **Retention:** 90 days for people who do not become clients; for clients, the host's own record-keeping rules apply (for a SEBI adviser, 5 years under the IA Regulations).
- **Hosting:** in India for the live link where the hosting provider allows.
- **Access:** host dashboard behind a bearer token for the hackathon; per-host accounts after.
- **Abuse:** rate limits per session and IP (T-12), input length limits in schemas, prompt-injection check before routing.
- **Secrets:** `.env` only; never in code, traces or chat.

## Abuse limits (T-12, `hello60/limits.py`)
| Limit | Default | Env override | Answer |
|---|---|---|---|
| Request body | 16 KB | HELLO60_MAX_BODY_BYTES | 413 |
| Money answers, topic hint | 40 characters | - | 422 |
| Question text | 500 characters | - | 422 |
| Requests per session | 30 a minute | HELLO60_RATE_SESSION_PER_MIN | 429 + Retry-After |
| Requests per IP | 600 a minute (a venue shares one Wi-Fi) | HELLO60_RATE_IP_PER_MIN | 429 |
| New sessions per IP | 400 an hour | HELLO60_RATE_CREATE_PER_HOUR | 429 |
| Questions per session | 10 (the host takes the rest in person) | HELLO60_MAX_QUESTIONS | 429 |
| Host sign-in tries per IP | 10 per 10 minutes | HELLO60_RATE_LOGIN_PER_10MIN | 429 |
| Malformed JSON | - | - | 400 |

Counters are per server, in memory. Set HELLO60_TRUST_PROXY=1 only behind your own proxy, so the real client IP is read from X-Forwarded-For. The host token is compared in constant time.
