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
