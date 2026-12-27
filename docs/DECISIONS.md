# Decisions (short records)

1. **Python only, no Omega** (Dec 27, Pankaj): one language, fastest for two people.
2. **Main host is a distributor or bank RM; SEBI adviser is the scoped version** (Dec 27, Swarit). Licence in config; same flow.
3. **Money check, not a portfolio review** (Dec 27): checks the person's cash, cover and goal only, never their funds or policies, because AMFI asks distributors not to offer free portfolio reviews.
4. **Eight topics; everything else to the host** (Dec 27, Pankaj).
5. **One session, no OTP, optional email** (Dec 27, Pankaj and review): fewer drop-offs, smaller data footprint. SMS needs TRAI DLT; WhatsApp API needs Meta approval.
6. **Savings mix: one tap, fallback 100 minus age between 30% and 70%** (Dec 27, Swarit asked for a practical default).
7. **Five Future AGI pieces in the core** (Dec 27, review): tracing, evals and datasets, knowledge base and prompts, gateway and guardrails, experiment. TrajectDB, Environments, Tasks, Annotations and Alerts are out for Jan 7.
8. **No self-scores in documents** (Dec 27, review).
9. **The agent asks, it doesn't advise** (Dec 27, Swarit asked for planner knowledge and conversation skills): planning knowledge picks the questions and shapes the host's brief; it never becomes a product pick or advice for a distributor's attendee.
10. **Facts live only in the rules library, with sources and expiry** (Dec 27): knowledge points cite rules; rules stay draft until Swarit verifies them; figures with a shelf life carry `valid_until`.
11. **Deterministic coach, no model in the discovery loop** (Dec 27): question choice and reflection are code, so they can't drift or be talked into anything; the model stays on the two narrow jobs.
12. **In-memory counters for one server** (Dec 27): rate limits, breaker and idempotency live in memory for the event-sized deployment; booking and approval stay safe across servers through the database.
13. **Planning methods, not rules of thumb** (Dec 27, Swarit: "Don't use simple rules"): every calculator now follows a named method with a cited source; unknown inputs fall back to the cautious choice (metro for health, cash only for term netting).
14. **Cautious by design** (Dec 27): wide return bands and five poor years after stopping make freedom ages later than version 1. Better that a person is pleasantly surprised than misled.
15. **Retirement money is not for the family's emergency** (Dec 27): term cover nets off cash and non-retirement savings only, never EPF, PPF or NPS.

16. **Cache pure calculators** (Dec 27): the year-by-year method is about 10x the work of version 1; results are cached by the person's current answers (bounded at 4,096), so a brief drafts in under 1 ms warm and the 120-person load test stays under its limit on Postgres.
17. **Phone screens in plain JS, no framework or build step** (Dec 27): one page, about 70 KB of our own code, served by the same app. Nothing to install for Pankaj, nothing to break on a judge's phone, and a strict security policy is easy to keep.
18. **No sign-up, value before any ask** (Dec 27, after studying Duolingo, Groww and CRED): people see their own Sixty before any request for a name or email.
19. **The agent is the interface** (Dec 27, Swarit: "The input has to be a conversation... That was our moat."): the form screens are replaced by one chat. The client reads amounts only to reply in the moment; the server's read-back and calculators stay the only source of numbers.
20. **Nothing unasked is assumed** (Dec 27, Pankaj's review): money-check answers that were not given stay unknown and are said as unknown; ranges replace guesses (emergency months); this replaces decision 13's "cautious choice" defaults (metro, salaried, no dependants, zero cover).
21. **Monthly spend includes EMIs** (Dec 27, Pankaj): the chat asks for everything the home spends, so EMIs are never added on top; they come out of the retirement base and the family-support figure, since loans are covered separately.
22. **Hand-off over a hopeless number** (Dec 27, Pankaj): when saving more can't realistically close the gap, the person hears a kind hand-off and the figure goes only to the host's brief.
23. **One frozen rule set** (Dec 27, Pankaj): config/assumptions.yaml is the only source (version 4 since Dec 28: return bands refreshed from market data on Swarit's yes); the spec and formulas pages are tested against it.

24. **One brain on the server (0.9).** The conversation moved from app.js to `POST /sessions/{id}/turn`. Reason: a
    server that never saw the conversation couldn't trace it, replay it, evaluate it or serve another channel, and two
    parsers already disagreed. The phone draws what comes back. The step endpoints stay for integrations.
25. **No digits in the agent's own words.** Every number is a typed value that names its source, and the policy gate
    proves the reply holds no other number. Reason: "where did this number come from?" must always have an answer.
26. **Contact details never enter the conversation.** They come from a form card, go straight to the contacts table
    and vanish from the screen once sent. Reason: the transcript and any model context stay free of personal data.
27. **Optimistic locking.** Every save names the version it read. Reason: a double tap or second tab must never
    overwrite answers silently; the loser retries once from a fresh read.
28. **Market facts, not market views** (Dec 28, Swarit: "enable the all to check and see live market data and answer
    based on that"). The agent quotes index levels and rates with source and time, and declines forecasts and timing.
    Live numbers never enter the projections, which use only the approved assumptions. Reason: a fact with a source
    is education; a view on where markets go is advice the host licence doesn't cover.
29. **Deeper look is optional and factual** (Dec 28, Swarit: "an option for a deeper profiling and analysis... This
    has to be optional"). Risk profile = the lower of capacity and willingness; the equity range per profile goes to
    the host only. Portfolio facts never name what to buy or switch. Reason: richer context for the host without
    turning Hello60 into an adviser.
30. **Gamified, not pushy** (Dec 28, Swarit: "gamified thru the journey. With confetti, rewards etc and showing
    completion ratio"). Progress counts only what people do for themselves; booking sits outside 100%; no streaks or
    countdowns; no confetti on a hard result. Reason: motivation without pressure towards a sale.
