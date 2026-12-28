# Ten more: towards a gold-standard entry

Swarit's brief (Dec 28): ten more additions across the user, the host, agent design, system design, database design and the app as a whole, remarkable in thought, function, design, engineering, security and scalability. The three known gaps (Future AGI proof, real users, submission basics) come anyway and are not in this round.

The rules from earlier rounds hold: numbers only from code, no forecasts or buy and sell calls, rules stay draft until a licensed check, nothing is sent without the host's yes, and no one at Hello60 handles key values.

## Plan v1

| # | Area | Addition |
|---|---|---|
| 1 | User | Take-home page: a printable one-page summary of their numbers, plus "download my data" |
| 2 | User | Read aloud and larger text |
| 3 | Agent | Ask a what-if in words: "what if I save 10k more and stop at 55?" |
| 4 | Agent | Follow-up drafts: the agent drafts a note for people who left an email and didn't book; the host sends |
| 5 | Host | Ops page: speed, errors, model and eval health |
| 6 | System | Background jobs that run once however many servers run |
| 7 | Database | Audit log of host actions |
| 8 | Security | Contact details encrypted in the database |
| 9 | Database | Indexes for event views |
| 10 | App | Welcome back for returning visitors |

## Review of v1: 6 of 10

| Gap | Why it costs points | Fix in v2 |
|---|---|---|
| Follow-ups would reuse booking consent for a new purpose | Breaks purpose limitation under the DPDP Act; a judge in BFSI will spot it | A separate, unticked "one follow-up from the host is fine" box on the email form; drafts only for people who ticked it; logged in the consent log |
| Follow-up drafts could carry made-up numbers | Same hallucination risk as the letter | Template from calculators and their own question; a model may polish only through the number guard and Future AGI checks; the host can edit; edits are checked again before sending |
| A plain audit log can be edited quietly | Not tamper-evident, so not much of a control | Each entry carries a hash of the one before; a verify step walks the chain and reports the first broken link; entries hold no personal data |
| Encryption with no plan for the key | A key in the code is worse than none; a lost key loses data | The key comes only from the environment (the host makes it with one command); several keys allowed so it can be rotated; without a key, /ready says so; existing rows are encrypted on the next save and a one-off command encrypts the rest |
| Words-to-what-if could guess silently | A wrong lever is a wrong answer | It reads amounts with the same parser as the five answers, says back what it understood, and falls back to the what-if sheet when unsure |
| Background jobs: no proof | "Scales" needs a test | A Postgres advisory lock picks one runner; a test starts two workers and checks one email per reminder |
| Indexes alone are not remarkable | Weak as a headline | Fold into #6 and #7 as the database work; replace with a host-side per-event setup (title, date, city, talk theme) that drives the poster, the pulse and which questions show first |
| Welcome back adds little | Low value | Replace with a "money check-up next year" calendar file on the take-home page, so the plan gets revisited |
| Read aloud through a cloud voice would leak what they typed | Privacy | Browser voices only, nothing leaves the phone; Hindi voice when the chat is in Hinglish |
| Ops page might show personal data | Privacy | Counts, rates and timings only, from the metrics already kept |

## Plan v2: 10 of 10

| # | Area | Addition | Proof it works |
|---|---|---|---|
| 1 | User | Take-home page with "check again next year" reminder and "download my data" | Page has no contact details; export test; no-store and noindex |
| 2 | User | Read aloud and larger text, browser voices only | Phone walk-through |
| 3 | Agent | What-if in words, read back before answering | Parser tests; falls back to the sheet |
| 4 | Agent and host | Follow-up drafts with their own consent, checked like the letter, sent only by the host | Consent, guard and approval tests |
| 5 | Host | Event setup: title, date, city and theme, used on the poster and pulse and to order topics | Tests on poster and topic order |
| 6 | Host and system | Ops page: speed, errors, model fallbacks, eval pass rate, job health | Values match the metrics |
| 7 | System | Jobs run once across servers (advisory lock), with retries | Two-worker test |
| 8 | Database | Tamper-evident audit log of host actions, with a verify step | Edit-one-row test fails verification |
| 9 | Security | Contact details encrypted at rest, rotatable keys, key from the environment only | Round-trip, rotation and no-key tests |
| 10 | Database | Event table, indexes for event views, migrations recorded | Postgres test suite runs everything twice |

Every addition ships with tests, keeps CI green and is checked on the live link.
