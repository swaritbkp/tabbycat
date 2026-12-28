# Ten features for a winning entry

Judges score four things equally: real value, works live, doesn't hallucinate, agent design, plus a bonus for Future AGI tracing and evals shown in the demo. Hello60's soul is behavioural nudging for young and middle-aged salaried people. Each feature below has to move at least one of those, be testable, and keep the rules we already hold: numbers only from calculators, no product picks, the host approves anything sent, personal data stays out of models and logs.

## Plan v1

| # | Feature | What the person or host gets |
|---|---|---|
| 1 | What-if levers | Sliders on the Sixty card: save more, stop at another age, raise saving each year |
| 2 | Goal planner | One goal (education, home, car, wedding, travel): cost then, saving needed a month |
| 3 | Promise future me | A Save More Tomorrow pledge to raise saving at the next pay rise |
| 4 | Letter from you at 60 | A short letter from their older self, built from their own numbers |
| 5 | Live Future AGI evals | Future AGI checks model-written text |
| 6 | Show working | "How I got this" under answers |
| 7 | Room pulse | A big-screen view for the speaker |
| 8 | Ask the speaker | Questions for the host shown live |
| 9 | Lead export | A CSV for the host's CRM |
| 10 | Venue-proof | Works on weak hall Wi-Fi |

## Review of v1: 6.5 of 10

| Gap | Why it costs points | Fix in v2 |
|---|---|---|
| Levers had no "cost of waiting" | Present bias is the biggest behavioural block; the plan didn't name it | Lever "start in N years" with the age it costs, shown first |
| Goal inflation had no source | A made-up rate breaks "doesn't hallucinate" | Each goal's rate is a rule with source, checked date and expiry, draft until a licensed check |
| Pledge could read as pressure | Ethics and licence risk | Opt-in only, the person picks the size, no product, can be cancelled; reminder is a calendar file they keep |
| Letter could invent numbers or promise returns | The worst hallucination in the app | Letter is a template filled from calculators; a model may reword it only if it passes our number check and Future AGI's hallucination and harmful-advice checks, else the template shows |
| Evals had no visible result | Bonus needs evals shown, not claimed | A host Quality page with pass rates per check, each result linked to the turn, plus the letter's live check in its transcript |
| "Show working" was vague | Judges can't see agent design | Each reply carries a receipt: tools run, formulas, rules with sources and dates, whether a model wrote words and which checks passed |
| Pulse could expose a person | Privacy at a public event | Counts only, ranges shown once 5 or more people, no names, no amounts |
| Q&A wall could show personal numbers | Same | Questions are already redacted; the wall also masks every number and email, and the host decides what to read out |
| CSV could leak or inject | Contact data and spreadsheet formula injection | Contact columns only for people who consented; cells that start with = + - @ are escaped; host sign-in required |
| Venue-proof had no test | "Works live" needs proof | Retry with the same turn id (the server already replays repeats); a test that drops the network mid-turn |

## Plan v2: 10 of 10

| # | Feature | Moves | Proof |
|---|---|---|---|
| 1 | What-if levers with cost of waiting | Value, nudging | Calc tests; card recomputes on the server |
| 2 | Goal planner with cited rates | Value, no hallucination | Formula tests; rules with sources |
| 3 | Promise future me, with a yearly reminder | Behavioural core | Freedom-age effect from calculators; .ics test |
| 4 | Letter from you at 60, double-checked | Memorable, no hallucination | Number check and Future AGI check, template fallback test |
| 5 | Live Future AGI evals and a Quality page | Bonus, no hallucination | Client tests with a fake server; live run on Railway |
| 6 | Show working receipts | Agent design | Receipt matches the turn log |
| 7 | Room pulse for the speaker | Works live, value for host | Aggregates and minimum-count tests |
| 8 | Ask the speaker wall | Value for host | Masking tests |
| 9 | Lead export for CRM | Business value | Consent and injection tests |
| 10 | Venue-proof chat | Works live | Retry test, installable app |

Every feature ships with tests, keeps CI green, and is checked on the live link before it counts as done.

## Status (Dec 28, 2026)

All ten are built, tested (361 tests, CI green) and live at version 0.11.0. Checked on the live link: the what-if levers, the goal and promise flows, the yearly reminder file, the receipt, the service worker, and the letter, which came back in the model's words after Future AGI's `detect_hallucination` and `is_harmful_advice` both passed on Railway.
