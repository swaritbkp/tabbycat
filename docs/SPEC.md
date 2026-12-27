# Hello60: build spec

Future AGI Hacks, Track 01. Team BilotaAI. Dec 27, 2026. One clean spec from v10 with Pankaj's changes, the second-opinion review and Swarit's Dec 27 decisions (distributor or RM as the main host, practical savings mix, eight personas). No new features. Formulas and worked examples are in a separate file.


## 1. Problem and goal

After a money talk, people come up with their own questions and already hold money somewhere. The follow-up feels like a sales call, so they keep what they have and few onboard. People move only for genuine value, never for gimmicks (Swarit's field view, about 20 years in wealth distribution). **Goal:** turn a talk into a meeting that leads to genuine onboarding, by answering the person's own question from their own numbers and giving an honest money check on cash, cover and goal.


## 2. Scope for Jan 7

- **Main version:** a mutual fund distributor or bank RM talking to prospective clients (company townhall, branch seminar, club, webinar). **Scoped version:** a SEBI-registered adviser, who may also show a plan after approval. One event mode (general). The licence lives in a config file; the flow is the same, only wording, labels and disclaimers change. IAP mode stays out.
- **Money check, not a portfolio review:** for distributors and RMs it looks only at the person's cash, cover and goal, never their funds or policies, since AMFI asks distributors not to offer free portfolio reviews. No "adviser", "advice", "plan" or "review" wording; tests enforce it. Pankaj's point 3 is kept this way for the main version.
- **Attendee:** salaried, 22 to 50, wealth creation under the new tax regime. 80C and the old regime come up only if asked.
- **Personas:** eight made-up attendees, 24 to 52, from Indore to Chennai, plus three hosts (docs/PERSONAS.md in the starter pack).
- **Cut:** IAP mode, Hinglish, partner invite, explain-simply, at-home split, OTP and resume link, live count, room board, quiz, Sixty picture, CRM connectors, WhatsApp API, TrajectDB, Environments, Tasks, Annotations, Alerts.


## 3. The flow: one session, about three minutes, no login

| Step | What the person does and sees | Number source |
|---|---|---|
| 1. Scan | QR or short link on the host's slide. Consent notice in plain English; AI use and the host's ARN or SEBI registration shown. | - |
| 2. Five questions | Age; monthly household spend (everything, EMIs included); monthly saving and SIPs (PF included); savings so far; age they want to stop working; one tap on how much is in mutual funds or shares. Month or year switch; each answer read back in lakh or crore; "don't know" widens the range. | Money parser |
| 3. Your Sixty | Wealth at 60 in today's rupees as two ranges: as now, and with saving rising 10% a year. Freedom age as a range (for example 60 to 71). Every number has a tap that shows its formula and assumptions. Returns are labelled as illustrations, not promises. | SIXTY_A, SIXTY_B, FREEDOM |
| 4. Ask your question | Pick one of eight topics or type a question. In-topic: a three-part answer (what is generally true, with a cited rule; what your numbers show; what needs the host). Out of topic: saved word for word for the host's meeting. | Topic calculators, rules library |
| 5. Money check (optional) | Ten quick inputs, each skippable: cash, EMIs, take-home pay, income type, term cover, health cover (own and employer), dependants, household, city. A skipped answer stays unknown and is said as unknown; nothing is assumed. Three checks: idle cash, cover, gap to goal. Shown as Looks fine, Worth discussing, Ask in your meeting (Keep, Worth a review, Ask your adviser for the adviser version). Never "switch", "sell" or "buy". | IDLE, COVER, GAP |
| 6. Next step | Book a slot with the host (call, video or in person), or leave an email to receive the answer without booking. Both opt-in. | - |
| 7. Host | Sees a cited needs brief (brief for an adviser): the five answers, the question in the person's words, the money check and honest gaps. Approves or edits the answer before anything is sent. | Brief cites calc ids |
| 8. Follow-up | Within an hour: the approved answer by email. Day before the meeting: a short agenda. After: a written summary of what was and was not recommended. No product push in the first two messages. | - |


## 4. The eight question topics

| Topic | Answered from | Goes to the host when |
|---|---|---|
| Is my SIP enough for my goal? | GAP: extra monthly saving at their stop age | They name a fund or ask what to buy |
| When can I stop working? | FREEDOM range | Pension or annuity choices |
| What if I raise my SIP each year? | SIXTY_B, freedom range with step-up | Product choice |
| How much emergency fund do I need? | IDLE target: 3 to 12 months of spend (EMIs inside), by income type and household; a range when those are unknown | Where to keep it |
| How much term cover do I need? | COVER: needs method (family support until the youngest is 25, plus loans, minus cash and non-retirement savings) | Which policy; an existing LIC or ULIP plan |
| Is my employer health cover enough? | COVER health flags | Which policy |
| How much will inflation eat? | Spend at stop age; today's vs future rupees | - |
| Will my savings so far be enough on their own? | FV of savings so far vs corpus needed | Tax, NPS tier or EPF withdrawal rules |

Everything else (specific funds, stocks, gold timing, loan prepayment, LIC surrender, tax regime, NRI matters, FD or SIP) goes to the host. A small classifier picks the topic; low confidence also goes to the host.


## 5. Numbers and assumptions

Inflation 6% (health costs 10%). Equity 7 / 10 / 13%, fixed income 5.5 / 6.5 / 7.5% (low, mid, high); the first five years after stopping earn the low band. Emergency fund 3 to 12 months by income type and household (docs/FORMULAS.md, version 3, frozen). **Savings mix from one tap** (hardly any 10%, about a quarter 25%, about half 50%, most 75% in mutual funds or shares); if skipped, **100 minus age, kept between 30% and 70%**; 30 / 70 after stopping work. Money must last to 90. Freedom age is always a range, high band to low band. All in code with unit tests; the model never writes a number.


## 6. Compliance and data

- Host's name, ARN (distributor) or SEBI number (adviser) and AI-use disclosure on every screen. Distributor and RM: "not investment advice" and the mutual fund risk line; needs brief only, no plan. Adviser: plan only after approval. The host approves every answer and brief.
- Returns shown as ranges with an illustration caveat; no product names, no "switch", "sell" or "buy"; No Misselling and Advice Authority Boundary evals run on every reply.
- DPDP: consent notice in English, one purpose, consent log; personal data stored only in our database, hosted in India; traces carry a random session id, ages and amounts, never name, phone or email; gateway guardrail masks personal data before the model. Delete on request, unless the person becomes the host's client, when the host's own record-keeping duty applies (5 years for a SEBI adviser).


## 7. Architecture and Future AGI

Python (FastAPI), Postgres, one orchestrator with tools: parse_money, run_planning_engine, classify_question, answer_topic, second_look, draft_brief, submit_for_approval. The model only classifies the question and words the answer inside a checked template.

| Future AGI piece | Job | Earns |
|---|---|---|
| traceAI tracing | Every tool call a span with its calc id; one full run shown in the video | Bonus 1 |
| Evals and dataset | 90-case adversarial test set (CTC vs take-home, "1.5" ambiguity, misselling bait, contradictions, out-of-topic questions) run on Hello60 and a plain chatbot | Bonus 2; doesn't hallucinate |
| Knowledge base and prompts | Rules library with sources; versioned prompts | Doesn't hallucinate |
| Gateway and guardrails | Personal-data masking, prompt-injection check, budget, failover | Works live |
| Experiment | Before and after scores for the one fix the evals force | Bonus 3 |


## 8. Proof and demo

- **Demo (3 minutes):** split screen against a plain chatbot on four traps, then one person's journey: question answered, second look, booking, adviser approval. Preloaded demo personas, so mentors can try it without typing personal data.
- **Evidence:** eval scores on the 90-case set; the bonus-3 fix before and after; 10 or more salaried testers; quotes from two or three advisers or RMs as context, not proof.


## 9. Build plan and owners

The starter pack already covers the parser, calculators, API, topics, money check, brief, follow-up, three host profiles, guards, tracing hooks, demo personas, the explain-this-number text and a seed eval set (tests pass, lint clean, and every worked example locked by a test; current counts are in the README). The task board (docs/TASKS.md) has 20 tasks with owners and acceptance tests; key dates below.

| Dates | Work | Owner |
|---|---|---|
| Dec 28 to 29 | Postgres, tracing live, gateway with guardrails | Pankaj, Swarit |
| Dec 28 to 30 | Rules verified; topic answers reviewed on personas | Swarit |
| Dec 30 to Jan 2 | Phone screens, host dashboard, abuse limits | Pankaj |
| Jan 3 | Booking and calendar file; 90-case held-out eval set | Pankaj, Swarit |
| Jan 4 | Live link frozen; baseline vs Hello60 evals; testers and host calls | All |
| Jan 5 to 6 | The one fix, video, README | Pankaj, Swarit |
| Jan 7, noon | Submit | Swarit |

**Open:** Future AGI workspace setup and the organisers' platform-access form (Swarit); questions to the organisers on prize split, TrajectDB and how judges see traces.
