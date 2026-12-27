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
