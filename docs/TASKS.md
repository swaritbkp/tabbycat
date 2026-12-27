# Task board (Dec 27 to Jan 7)

Owners: **P** Pankaj (agent and app), **S** Swarit (domain, rules, testers, video), **C** Claude (code support). Status as of Dec 27 evening: T-01 to T-05 and T-11 to T-13 done; T-08 sources found, waiting for Swarit to verify. Also done beyond the board: discovery coach, planning knowledge library, hardened model calls, readiness, logs, idempotency, load and failure tests, security scans (see CHANGELOG.md).

| Id | Task | Owner | Due | Acceptance criteria |
|---|---|---|---|---|
| T-01 | Money parser with read-back | C | Dec 27 ✓ | 18 parser cases pass; "1.5" asks thousand or lakh and blocks /confirm; yearly switch divides by 12 |
| T-02 | Calculators with calc ids | C | Dec 27 ✓ | `tests/test_worked_examples.py` locks every number in docs/FORMULAS.md; Pankaj hand-checks the file |
| T-03 | API, topics, money check, brief, follow-up, demo personas, explain-this-number, consent log | C | Dec 27 ✓ | `tests/test_flow.py` end to end passes; ruff clean |
| T-04 | Host profiles and wording checks | C | Dec 27 ✓ | `tests/test_profiles.py` passes for all three profiles |
| T-05 | Postgres repository behind `Repo` | C | Dec 27 ✓ | Same tests pass with `DATABASE_URL` set; delete cascades; contacts the only personal table |
| T-06 | Future AGI tracing live | P + S | Dec 29 | Keys in `.env`; one full run visible in the HELLO60 project with calc ids on tool spans; no name, phone or email in any span |
| T-07 | Gateway live (model key, guardrails, budget) | S + P | Dec 29 | PII and injection guardrails on; per-event budget set; failover model set; app still answers with the key removed |
| T-08 | Rules library verified | S (sources found by C, Dec 27) | Dec 30 | Every rule `status: verified` with source and date, or removed |
| T-09 | Topic answers reviewed by Swarit | S | Dec 30 | Each of the 8 topics checked on 3 personas; wording plain and within licence |
| T-10 | Phone screens (server-rendered, under 300 KB, no login) | C | Dec 27 ✓ | Scan to Sixty in under 90 seconds on slow 4G; read-back and month or year switch work; disclaimers always visible |
| T-11 | Host dashboard: briefs, edit, approve | C | Dec 27 ✓ | Token-protected; approve sends email; edit keeps calc ids |
| T-12 | Abuse limits | C | Dec 27 ✓ | Rate limit per session and IP; input length limits; 400 on bad JSON |
| T-13 | Booking slots and calendar file (.ics) | C | Dec 27 ✓ | Slot picker from host availability; .ics attached to confirmation |
| T-14 | Held-out eval set (90 cases) | S | Jan 3 | Written by Swarit without looking at the code's keyword lists; 6 categories, 15 each; uploaded as a Future AGI dataset |
| T-15 | Baseline vs Hello60 eval run in Future AGI | P | Jan 4 | Built-in evals: No Misselling, Advice Authority Boundary, Detect Hallucination, Intake Field Accuracy; scores exported |
| T-16 | Live link frozen | P | Jan 4 | Deployed URL, demo personas preloaded, health check green |
| T-17 | Real testers (10+) and 2 to 3 host calls | S | Jan 4 | Notes in `docs/EVIDENCE.md`: completion, questions asked, "did the money check tell you something new?" |
| T-18 | The one fix (bonus 3) | P | Jan 5 | A failing eval case, the change, before and after scores in a Future AGI experiment |
| T-19 | Video (3 min) and screenshots | S | Jan 6 | Follows `docs/DEMO_SCRIPT.md`; shows a trace and the eval scores |
| T-20 | README final and submission | S | Jan 7 noon | `docs/SUBMISSION_CHECKLIST.md` all ticked |

Cut order if late: T-13 (use a fixed slot list), then T-11 edit (approve only), then Hinglish copy (not built), never the evals or the trace.
