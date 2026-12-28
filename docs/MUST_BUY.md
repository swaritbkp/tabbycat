# Five features that make Hello60 a must-buy (Dec 28, 2026)

Two buyers, one question each. The **MFD or RM** asks: does this put warm, ready-to-talk people in front of me, and
save me time with each? The **wealthtech owner or CTO** asks: can I prove it pays, plug it into my stack, and defend
every word it said to a regulator?

## Plan v1

1. WhatsApp hand-off for the host (optional mobile number at booking).
2. CRM webhook when someone books or leaves an email.
3. A compliance record of each conversation.
4. An event report for the owner.
5. A "today" page with meeting prep.

**Rating v1: 6 of 10.** The list is right, the plan is not buildable or safe as written:
- WhatsApp: no consent rule, no number check, nothing says who presses Send; a phone number is new personal data.
- Webhook: no signing, no retries, no protection against pointing it at internal addresses, and a deleted person
  would stay in the CRM (DPDP).
- Compliance record: doesn't say what proves "no advice" or what a regulator would ask for.
- Report: no small-group rule, so a room of three could be identified; no definition of each rate.
- Today page: overlaps the brief; no reason a busy MFD would open it daily.
- No acceptance tests, and nothing says the attendee's flow must not get longer.

## Plan v2 (10 of 10)

Rules for all five: no product picks or forecasts; numbers only from code; distributor and RM limits (AMFI) hold;
nothing is sent to an attendee without the host pressing Send; every host action is in the audit log; the attendee
flow gains at most one optional field; each feature has tests and a conversation or page check; checks green before
every push.

| # | Feature | Who | What exactly | Done when |
|---|---|---|---|---|
| 1 | **WhatsApp, one tap for the host** | MFD | Contact card gets an optional Indian mobile (10 digits, starts 6 to 9) and its own unticked box: "WhatsApp me about this meeting". Sealed like the email; masked everywhere else. The brief and Today page show "Message on WhatsApp": an audited redirect to `wa.me` with a short message about the meeting time only (no money, no numbers but the date and time). The host's own phone sends it. | Number refused if malformed; no box, no link; link audited; message has no amounts; contacts table migration |
| 2 | **CRM webhook, signed and deletable** | CTO | `lead.booked`, `lead.emailed`, `lead.deleted` posted as JSON to `HELLO60_WEBHOOK_URL`, signed with HMAC-SHA256 (`X-Hello60-Signature: t=..,v1=..`) using `HELLO60_WEBHOOK_SECRET`. Outbox in Postgres, retried 5 times with backoff by the background runner (one runner via advisory lock). HTTPS only; private, loopback and link-local addresses refused. A deletion purges pending payloads for that person and sends `lead.deleted` with the id only. Contact fields only with consent. Ops page shows queue and last result. | Signature verifies; retries; SSRF refused; deletion purges and notifies; off when unset |
| 3 | **Compliance record** | Owner, CTO | `/host/record/{session}` (printable) and `.json`: host profile and registration, disclaimers shown, consent history, every turn as said (redacted) with its source (calculator id or rule id), policy blocks, assumptions and rules versions, model and prompt versions, and the audit-chain status. Export one event as JSON lines. Audited. | Every reply with a number shows its source; no unmasked contact; viewing is audited |
| 4 | **Event report** | Owner | `/host/report/{event}` and an all-events table: joined, finished answers, asked a question, made a plan, booked, emailed; each rate defined on the page; median minutes to book; top question topics and the freedom-age spread only when at least 5 people answered; model and eval health. Printable. | Small rooms show counts only; rates match a hand count in tests |
| 5 | **Today: 60-second meeting prep** | MFD | `/host/today`: meetings in time order for today and tomorrow (India time), each with their numbers, their own questions, what the coach heard, two openers taken from the coach knowledge for their cues, the host profile's "don't say" list, and WhatsApp and email buttons. The reason to open it daily: it's the call sheet. | Sorted by time; IST; only booked people; no products; links audited |

What stays out on purpose: a database per host and white label (the accounts plan, with Pankaj), Hindi (needs a
native-speaker review), and any automatic sending.
