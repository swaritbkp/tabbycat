# Changelog

## 0.15.3 (Jan 2, 2027, branch fix/after-rerun, not merged until Pankaj reviews): Pankaj's plan after the rerun
- A question about the saved plan ("jo plan bataya tha, wo phir se dikhao") shows what is kept, asks "Is that you?"
  first on a remembered phone, or asks for the return code in a new chat. It never opens meeting slots.
- "Beti 5 saal ki hai" is kept without "meri" (not a friend's or a brother's child). A baby on the way is one more
  child, the youngest aged zero, counted once a chat; the pregnancy itself is never kept or said back.
- A goal said in passing ("shaadi 4-5 saal mein, 25 lakh budget") runs the goal planner, using the sooner year of a
  range and saying so; "budget 25 nahi, 35 lakh" updates that goal, never the spend. What's missing is asked.
- Pay with a question gets the question answered. A bare amount ("30k") after "how much do you save a month now?"
  is the new monthly saving, read back for a yes.
- Age, spend, saving, savings and stop age in the first message ("35M, FIRE by 45, expenses 80k/month", "12 saal job
  bachi hai") are said back and not asked again; pay is never used; the question is answered after the Sixty.
- Pankaj's patch (Jan 2): a loan term ("loan bacha hai 10 saal ka"), a friend's child, "not pregnant yet", and
  things owned, sold or paid for are no longer read as a child, a baby or a goal; a new question while a goal's
  amount or years is asked leaves the goal and saves nothing; "next year" is one year.
- Memory keeps only the kinds of investments held, never amounts, as the offer says (memory service too).
- Short general facts, with sources, for credit card dues (RBI), paying off a loan or investing (RBI pre-payment
  rules), PMS and AIF minimums (SEBI) and market falls. No recommendations; what suits them stays with the host.

## 0.15.2 (Jan 1, 2027): Pankaj's fix 3
- "What do you remember about me?" names everything kept, children and city included, and ends "That's everything"
  (Pankaj's patch).

## 0.15.1 (Jan 1, 2027): Pankaj's persona test (60 Hinglish questions on live)
- Pay, or a budget for one event ("beti ki shaadi ka budget 25 nahi, 35 lakh rakho"), never changes spend, save or
  savings, whatever the model picked; pay after the money check is said back with a question about saving.
- Typing at "Is that you?": a yes or "haan main hi hoon" is the Yes button, "forget me" asks "Is that you?" first and
  then forgets, anything else keeps asking. A plain "forget me" works during the five questions too.
- Forgets run one at a time in the memory service and the app waits up to 10 s (30 s for a forget): eight at once no
  longer tell everyone memory is down.
- The shares question reads whole words ("kitna" no longer means "Most of it"), and none, zero, nothing, no MF yet
  and kuch nahi are answers.
- `python -m hello60.clear_event <event>` clears test people's memory: a dry run first, only people seen under that
  event alone, counts only.

## 0.15.0 (Jan 1, 2027): angels, a client acquisition agent with memory that grows (freeze lifted by Swarit and Pankaj)
- Memory service v2 on Omega Memory: revisions that supersede (bitemporal envelope, provenance header, per-answer
  times), structured plan details, a phone token, a hash-chained journal, a per-person verifiable export.
- Facts said in passing: family and city kept and used; unknown facts get "I don't know"; details never kept get a
  plain line saying what is kept; two values at once get a question.
- A return visit names last time's goals and promise; the money check skips what they already told.
- On their own phone (they say yes to "Is this your own phone?"), it asks "is this you?" from an HttpOnly cookie; "No" and "Not on this phone" make the phone forget.
- "Are you the same person?" before an age far from the kept one changes anything.
- A forget with the memory service down is queued and finished later, never claimed early.
- A forgotten answer also leaves this chat's record and the reply cache.
- The host's brief opens on what changed since last time; returners rank higher; the funnel counts remembered and came back.
- What I keep: each fact, its day, the old value, the journal, and a download.
- A guard switches to checked wording on its own when Future AGI fails the model's wording too often in an hour.
- Robustness harness (ours, with its two cheating agents): Hello60 210 of 210, memory off 70, cheaters 19 and 30.
- Fixes from Pankaj's review (Dec 31), each with a test that failed first: a forget after a detail is added is done and
  checked, not "queued"; a queued forget that finishes clears this chat's copy too; the phone is remembered only when
  they say it is their own; the offer names everything kept; only their own children count, each age is one child,
  and grown children are asked about; a plain "I'm 61" after someone's code asks "are you the same person?".
- Booking slots look 120 hours ahead, not 48, so a full set of six is offered at any time of the week (Pankaj).
- MIT licence.

## Dec 31, 2026: ready for the video (docs and proof; the only code change is one error message saying six answers)
- README: Omega Memory near the top, against the track's test, with steps to start the memory service; checked by
  following it from two fresh clones.
- Demo script in Pankaj's running order, with lines checked on the live app.
- The 90 held-out questions: 83 on the first run, 90 of 90 after the fixes on the live app (0.14.4); both result files
  are in evals/heldout/.

## 0.14.4 (Dec 30, 2026): Show message again (asked by Pankaj)
- An approved brief that wasn't emailed (email off) has a "Show message again" link on the host page, so the host
  can copy the message after the first time. It only shows the message; nothing changes.

## 0.14.3 (Dec 30, 2026): step 4 of Pankaj's plan (branch fix/copy-message)
- The contact step says "so Neha can reach you", not "for the confirmation".
- With email off (no HELLO60_SMTP_URL), the host sees "Copy message" in place of "Send": approving shows the
  message, the address and the subject to copy and send from their own email or WhatsApp. The brief is "approved",
  never "sent". With email on, nothing changes.
- With email off, the server log never prints the email address or the message text (it used to print both).
  Reminders aren't marked as gone while email is off.

## 0.14.2 (Dec 29, 2026): six fixes from Pankaj's live phone test (branch fix/live-phone-test)
- Privacy: calendar files (meeting, promise, check-up, and the email attachment) no longer carry the session id,
  which opens the chat's answers and its delete. Each event's id is a keyed hash (HMAC with a server secret), the same for the same booking.
- Privacy: a return code never reaches the AI model. A message with a code is never sorted by the model, and every
  model call scrubs codes as a second guard (Future AGI eval inputs too). A code typed in a running chat is no
  longer a yes: the chat says to open a new chat and type it there.
- Privacy: "Delete my answers" erases what Omega Memory keeps too. If the memory service is down, nothing is
  deleted and the person is told to try again, so it never says "deleted" while the memory is still there.
- Goal years read 1 to 30, including the 2 and 5 buttons, "like 8" and "5 years".
- "After 75" is said once: a promise or step-up that still leaves work optional only after 75 says so, and what
  it does raise (the money at sixty). No more "between after 75 and after 75" or "at after 75".
- A booking no longer promises a confirmation email (none is sent at booking): "Your meeting is booked. Add it to
  your calendar." (exact wording from the brief)

## 0.14.1 (Dec 29, 2026): one fix
- "My expenses went up by 10k to 70k" now reads ₹70,000, the amount it is now, not ₹1,00,000. When a message
  gives both the difference and the new amount, the new amount wins and the read-back shows the old one beside it
  (found by Pankaj; this runs with memory off too). Memory evals now 68 cases.

## 0.14.0 (Dec 29, 2026): Omega Memory (branch feature/omega-memory; brief from Pankaj)
- Pankaj's seven fixes: a forget is asked first, naming what goes, and questions never erase memory; the model sorts
  forget, change and recall (intent and answer only), narrow rules when it's off; "by 10k" changes by 10k and the
  read-back shows old beside new, and one item's cost never replaces home spend (this applies with memory off too);
  the shares answer is remembered (six answers); "forget me" clears this chat's answers or says what stays with the
  host; the service's /health makes a real write and it listens on IPv6; a right code passes the overall wrong-code
  limit. The remember offer is now a Remember me button that never takes the next message as a no (with memory
  on, the held-out run had dropped to 64 of 90; now 75 of 90, the same as main). Memory evals now 67 cases.
- Review pass (6.5 to 10): one-tap return (a code kept on the phone by choice, or a private return link); "what do
  you remember about me?" read from Omega; 15 ways to change and 19 ways to forget, Hinglish included; "since last
  time" with both freedom ranges from the calculators; one record per person and a code index (measured to 2,000
  people); a span, counts and latency for every memory step, /ready and /metrics on the service; erasure receipts;
  a cap on new people; 50 memory evals, 50 of 50 on the real service, in CI.
- memory-service/: a small TypeScript service on `@future-agi/omega-memory` 1.15.3 (pinned). Omega's sealed file
  store is the store of record; one user-scoped record per answer; verifiable deletion; a token from the Python app.
- The chat asks once, after the first Sixty, whether to remember the five answers (default no). A yes gives a return
  code (letters only, stored as a hash, 30 days, wrong tries limited). A new chat with the code reads the answers back
  for a yes before any calculation, and asks only for answers memory doesn't have.
- "I spend 70k now" is read as a change; once confirmed it replaces the remembered amount. "Forget my savings"
  erases that answer; "forget me" erases everything. If the service is down the chat says so and carries on.
- The code never reaches the transcript, the reply cache or a log. Once a code runs out, an hourly sweep erases
  that person's answers too.

## 0.13.1 (Dec 28, 2026): faults found by the 90 held-out questions (docs/FIX_LOG.md)
- Reading amounts: Hindi numbers up to 99 and quarters ("pachpan hazaar", "paune do lakh"), several amounts added up
  and shown, ranges with a unit on both sides, and a question back when amounts could mean two things.
- What-ifs: "never invest another rupee" is no longer read as saving more; "to 30k" is the new total, not 30k more; a
  large amount with no "a month" is asked about.
- "At what age can I retire?" gets the stop-age answer by rule. Cash above total savings is questioned once.
- "That's enough" can be typed in the money check. The held-out set, its runner and the first run are in evals/heldout.

## 0.13.0 (Dec 28, 2026): five must-buy features
- WhatsApp hand-off: optional mobile with its own consent, sealed like the email; an audited one-tap link for the host
  with a message about the meeting only.
- Signed CRM webhook (lead.booked, lead.emailed, lead.deleted) with an outbox, five retries, SSRF protection and DPDP
  delete propagation.
- Compliance record per conversation (page, JSON, event export), event report with defined rates and the
  five-person rule, and the Today call sheet with 60-second prep.

## 0.12.1 (Dec 28, 2026): fixes from Pankaj's review (details and the recorded "before": docs/FIX_LOG.md)
- No model rewording of any answer with personal numbers; plainer stop-age wording; expenses questions go to the
  inflation answer by rule.
- EMIs: ask when they end and say the assumption; "2 lakh 50 thousand", "CTC 18 lakh" and "80k in hand" read right.
- A kind word when someone mentions a death. Deeper look and statement upload off for distributor and RM hosts.
- Conversation evals can run on the live model (the image now carries evals/) and report how many model calls ran.
- Quick replies sit inside the chat column on wide screens, with "Type my own" whenever typing is possible.
- Strict types on core modules, coverage at least 86% in CI, a CycloneDX bill of materials, security.txt, a page-weight
  budget test, and a load-test script.




## 0.12.0 (Dec 28, 2026): gold-standard round
- What-ifs asked in words, read back before answering; take-home page with a check-up reminder and data export;
  read aloud and larger text with the phone's own voice.
- Follow-up drafts only with their own consent (R-FOLLOWUP-CONSENT), checked like the letter, sent once by the host.
- Event setup (title, city, date, theme), ops page, tamper-evident audit log, contact encryption at rest with key
  rotation, single-runner background jobs (advisory locks), events table, event index, schema_migrations.
- Prompts upgraded (read_reply v2, route_message v2, classify_question v3 with topic titles, answer_wording v3,
  letter_wording v2) with the old versions archived, and a prompt lab that measures new against old on the model.

## 0.11.0 (Dec 28, 2026): ten features for the final
- Model live: the gateway key allows `openrouter/openai/gpt-4o-mini`; HELLO60_MODEL now uses that name.
- What-if levers on the Sixty card (save more, yearly rise, stop age, start later) with the cost of waiting three
  years; read only, calc ids WHATIF and DELAY.
- Goal planner (education 10% a year, others 6%, each sourced) with a mix that gets safer as the goal nears (GOAL).
- Promise future me: a Save More Tomorrow pledge with its effect on the freedom age and a yearly .ics reminder
  (PROMISE). Opt-in, no product, can be dropped.
- A letter from you at 60, from calculators. A model may polish it only if our number guard and Future AGI's
  detect_hallucination and is_harmful_advice checks pass; otherwise the checked letter shows.
- Future AGI evals live (slim client for the eval API, keys from the registry); a sample of reworded answers is
  checked afterwards; host Quality page with pass rates and a planted-error test.
- "How I got this" receipt under every turn that ran a tool, built from the turn's own record.
- Host tools: room pulse for the big screen (counts only; spread after five people), a question wall with numbers
  and emails masked, and a lead CSV for CRMs (contacts only with consent; formula cells escaped).
- Venue-proof chat: a turn that can't go waits in an outbox and resends with the same id when back online; service
  worker and manifest so the chat reopens without a connection and installs to the home screen.
- Two new badges: Goal mapped and Promise to future me.

## 0.10.0 (Dec 28, 2026): deeper look, progress and badges
- Optional deeper look (offered once after the money check, or from the menu): a risk profile from capacity (scored
  from answers already given) and willingness (six questions adapted from Grable and Lytton), the lower one wins;
  what they own, tapped in or read from a CAS statement (casparser, in memory); portfolio facts with no picks. The
  host's brief gets the profile's usual equity range; the person hears only the comparison. Rules R-RISK-* and
  R-CAS-PRIVACY.
- Statement upload: 5 MB, 40 pages, 20 seconds, three a session an hour; file, password, PAN, contacts, folios and
  transactions are dropped at once; never logged, cached or put in the transcript.
- Progress ring, seven badges drawn as postage stamps, confetti for good moments only (never for a hand-off, never
  with reduced motion). Booking earns a badge but isn't part of 100%.
- Fuzzing found a latent bug: a correction typed on the "change something" screen could reach a move the state table
  didn't allow. Fixed.

## 0.9.3 (Dec 28, 2026): market facts in the chat, return bands refreshed
- Return bands refreshed from market data on Swarit's yes (assumptions version 4): shares 8 / 11 / 13% (was 7 / 10 /
  13%), fixed income 6 / 7 / 8% (was 5.5 / 6.5 / 7.5%); the term-cover discount follows the fixed-income middle (7%).
  Sources in rules/rules.yaml (R-RETURN-BANDS). Every worked example, persona and golden test recomputed.
- The agent answers "where is the Nifty?", "what's the repo rate?" and similar with facts only: live Nifty and Sensex
  level, day and year change (Yahoo Finance, no key, may be delayed up to 15 minutes, cached five minutes, three-second
  timeout, paused after a failure), and dated rates from config/market_facts.yaml (repo, CPI, PPF, EPF, SBI FD,
  10-year bond, Nifty long-run return), each with source and date. A fact past its expiry is not quoted.
- Forecast and timing questions ("will the market fall?", "good time to invest?") get a plain no and go to the host.
- Market data never feeds the projections; a test checks calc.py doesn't import it. GET /market shows what's quotable.

## 0.9.2 (Dec 28, 2026): security review to 10 of 10
- Security headers on every response (nosniff, no framing, no referrer, COOP, CORP, HSTS behind HTTPS, no-store on
  personal responses); host pages get a CSP that allows no scripts.
- Host token must be at least 24 characters or the host side stays locked (and /ready says so); sign-out added.
- Host forms must come from this site (Origin or Referer), on top of the SameSite=Strict cookie.
- Rate limits can't be dodged with a typed X-Forwarded-For: uvicorn trusts no proxy headers; the app takes the
  proxy's own entry. Poster links use HELLO60_PUBLIC_URL or https behind HTTPS.
- Validation errors no longer echo input; host forms are never replayed by the idempotency cache.
- Email: verified TLS before login, SMTPS supported, line breaks refused in address and subject.
- Retention: booked or emailed answers deleted 90 days after the meeting or request (HELLO60_RETAIN_BOOKED_DAYS).
- Supply chain: dependencies pinned with hashes, base image by digest, Actions by commit weekly.
- 28 security tests (tests/test_security.py); threat model in docs/SECURITY_PRIVACY.md.

## 0.9.1 (Dec 28, 2026): personal data, closed off
- Masking now also covers UPI ids, card and bank account numbers, IFSC codes, passport and voter ID numbers,
  lowercase PAN and Aadhaar written with dashes; amounts and ages are untouched (tests for both).
- Tool spans no longer record arguments or results (a booking's name and email could have reached a trace).
- Tap values are masked in the transcript too.

## 0.9.0 (Dec 28, 2026): one brain on the server
- Principal review: 6.5 of 10, with three critical findings. All fixed in this release.
- The agent loop: `POST /sessions/{id}/turn` (perceive, decide, act, check, respond), explicit stages and moves,
  traced tools over one service layer, one policy gate (grounding, licence words, promises, privacy), redacted
  transcript (`GET /sessions/{id}/transcript`), agent card (`GET /agent`), live counters (`GET /metrics`).
- One reader for everything people type (agent/nlu.py); parse.js deleted. Words like "thirty one" read as ages.
- The model reads messy replies and routes free messages with JSON schemas; a number it reads must be in what the
  person typed, and the person still confirms it. Topic sorting moved to a schema too.
- Injection check widened ("ignore all previous instructions" slipped through) and applied at every stage.
- Stale taps get the current buttons; repeated turn ids get the first reply.
- Optimistic lock on sessions; booking saves slot, contact, consent and brief in one transaction.
- Contact details only through a form card, never in the transcript; EMIs above spend caught at the question.
- `session.id` on every span; one `agent_turn` span per turn.
- 44 conversation evals with a grounding score (414 of 414 replies with numbers name their source); in CI.

## 0.8.0 (Dec 27, 2026)
Pankaj's review (one test each, tests/test_pankaj.py, tests/test_docs_match.py, parser cases):
- Nothing unasked is assumed: skipped money-check answers stay unknown and are said as unknown; ranges replace guesses; the phone no longer sends a default income type or dependants count; the money check asks for city.
- Monthly spend includes EMIs, counted once; EMIs above spend are refused; zero take-home is said plainly.
- Income typed at the spending or saving question is noticed and the question asked again; typed skip, no idea and nothing are understood; corrections like "actually I spend 60k" update the answer and rework the result.
- A question typed during the coach is answered or saved for the host, never thanked as an answer.
- LIC, small cap, mid cap, FD or SIP and other product questions go to the host.
- Near the stop age with little saved, or when the gap would need more than the whole spend each month: a kind hand-off instead of a monthly figure.
- First screen shows the registration, "not investment advice" and consent; "checks anything emailed to you" replaces "checks every answer"; the super top-up line and "planning fact" are gone.
- One frozen rule set (assumptions version 3); spec, formulas and worked examples updated and tested against it. The number guard now compares units, so ₹5 lakh can't become ₹5 crore.
Also: a coach that follows themes people raise and answers in Hinglish; host event funnel and call-first order; QR poster per event; meeting reminders; 30-day deletion of unbooked answers; signed host session; share-with-family card; chat kept on the phone for 7 days; mic button; a draft after-tax view, off until the tax rules are verified.

## 0.7.1 (Dec 27, 2026)
- Chat parsing moved to hello60/static/parse.js with 30 node unit cases in CI (ranges take the middle, CTC and package read as yearly, "no idea" is not zero, several numbers prefer the one with a unit).
- Dockerfile (non-root, health check, one worker in memory or two with Postgres), docker compose with the app, and a CI job that builds and starts the image; RUNBOOK section on putting it online.
- Accessibility: zero axe-core violations on the chat and the Sixty card (one page heading, card headings in order); `make ui` with AXE set checks it.
- evals/export_datasets.py (`make datasets`): Future AGI upload files with Hello60's answers and the context they cite, plus the plain-chatbot baseline when it exists.

## 0.7.0 (Dec 27, 2026)
- The phone side is now one conversation with the agent, replacing the form screens: free typing with quick replies, amounts read from natural phrases, an unclear amount settled in one tap, a question asked mid-way kept and answered after the result, read-back and Sixty as cards, Hello60 talking the result through (range, goal, gap, the step-up lever), the discovery coach's follow-ups, own questions answered in three parts, the money check as nine skippable questions, and booking with slot, consent and confirmation cards. The chat survives a refresh.
- scripts/ui_walk.py walks the whole conversation in a phone-sized browser and fails on any console error.

## 0.6.1 (Dec 27, 2026)
- UI review of the phone screens (7.5 before, 10 after; docs/SCREENS.md): number pad with thousand, lakh and crore buttons; money check in three steps; fewer topic chips with earlier answers folded; clearer freedom wording with the goal on the strip and a band past 75; welcome shows the strip idea instead of numerals; host card on booking; offline notice; vibration on key moments; class clash and hidden-element fixes.

## 0.6.0 (Dec 27, 2026)
- Phone screens (T-10): welcome, five questions and one optional tap, read-back, Sixty with the life strip and step-up switch, ask, prepare the call, money check, booking and confirmation. Plain JS and CSS, self-hosted Anek Latin font, 159 KB first load (about 110 KB with compression), strict Content Security Policy, works on bad Wi-Fi (answers kept on the phone, retries in place), phone back gesture, reduced motion, screen-reader text for the strip.
- The result now carries the freedom range with a 10% yearly step-up, the person's age and stop age, and the gap and extra saving for the stop age.
- Calculators' cache accepts keyword arguments and builds its key faster; the retirement-need loop does less work per year (same results to the rupee).
- The load test now starts a real server process (two workers with Postgres, as in the Dockerfile), so it times the app rather than the test client.
- docs/SCREENS.md: research on nine apps, design tokens, screens and the review; scripts/ui_walk.py walks every screen in a browser.

## 0.5.0 (Dec 27, 2026)
- Calculators version 2: planning methods replace rules of thumb. Emergency fund by income type and household (3 to 12 months); term cover by family needs (support until the youngest is 25, less spouse income, plus loans, minus cash and non-retirement savings) with a life value check; health cover by city tier, family and age, own base kept apart from employer cover, super top-up for the rest; wider return bands (shares 7 to 13%, fixed 5.5 to 7.5%); sequence risk (first five years after stopping at low returns); retirement spending with 10% health inflation, child costs ending and EMIs only if they run past the stop age; EMI-to-income levels and a spending-above-income flag; already-free check.
- Money check takes optional income, household, income type, city, youngest dependant's age, spouse income, retirement savings, child costs, EMI end age and moved-back-from-abroad; unknowns fall back to the cautious choice.
- 9 edge personas (no savings, overspending, 55 and over, single parent, moved back from abroad, gig income, very high EMIs, already free, variable pay with no dependants); 7 new coach questions and 7 knowledge points for them.
- A second implementation of every method in the tests, sharing no code with the calculators, agrees with all 17 personas to the rupee.
- 7 old rules replaced or merged; 11 new rules with sources (Aon medical trend, NSE index data, insurer sum-insured guidance, the 3-6-12 emergency guideline, lender FOIR).

## 0.4.0 (Dec 27, 2026)
- Deeper planning knowledge: 18 new sourced rules (new-regime tax, capital gains, EPF tax limit, PPF, NPS exit, health waiting periods, nominations, fund categories) and method rules; `knowledge/library.yaml` v1 with 18 cited points by planning area, used in the brief.
- Two new coach questions: EMI load and income steadiness.
- Pipeline: typed config validation with cross-references (app fails fast), request ids, JSON logs without personal data, idempotency keys, error envelopes, `/ready`, `.env` loading.
- Tests: load test (120 people at once, server p95 under 250 ms) and failure tests (flaky or slow model, failing storage).
- Postgres connection pool.
- Supply chain: `requirements.lock`; CI adds a config check, a docs check, pip-audit, bandit and a secret scan.
- Evals: 70 cases, adding knowledge points, licence and grounding checks.

## 0.3.0 (Dec 27, 2026)
- Discovery coach: up to three open questions, one at a time, chosen from the person's numbers (six-step process, six areas, SPIN).
- Brief laid out on the six planning steps.
- Model calls: short timeouts, retry, fallback models, circuit breaker, per-person budget, fenced input, output guard, versioned prompts.
- Approve API takes the answer in the body, re-checks edits and never sends twice.
- Postgres storage (T-05), abuse limits (T-12), host dashboard (T-11), booking slots and calendar file (T-13), sources for every outside rule (T-08 support).

## 0.2.0 (Dec 27, 2026)
- Starter pack: money parser, calculators, API, eight topics, money check, brief, three host profiles, demo personas, seed evals.
