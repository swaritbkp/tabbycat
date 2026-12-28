# Speed targets and what was measured

## Targets (for a talk of up to 300 people)

| Measure | Target |
|---|---|
| Reply time without the model, 95th percentile | under 300 ms |
| Reply time without the model, 99th percentile | under 1.5 s |
| Failed turns | 0 |
| Readiness | `/ready` 200 within 30 seconds of a deploy |

Replies that use the model add the model's own time (about 1 to 2.5 seconds on `gpt-4o-mini` through the Future AGI
gateway); the answer never waits more than the timeout, after which code's own words go out.

## Measured (Dec 28, 2026; `scripts/loadtest.py`)

Real server with two workers on Postgres 16, model off, on a 4-core machine that also ran the load generator.
Each person has their own connection, scans the QR at a different moment in the first 5 seconds, and reads for 1.5 to
4 seconds before each of 16 taps or messages (the whole conversation, a question, a what-if and a goal).

| People at once | Turns | Errors | Turns a second | p50 | p95 | p99 |
|---|---|---|---|---|---|---|
| 300 | 4,800 | 0 | 81 | 9 ms | 33 ms | 521 ms |
| 500 | 8,000 | 0 | 131 | 11 ms | 114 ms | 1,090 ms |
| 100, no reading time (most it can take) | 1,600 | 0 | 247 | 310 ms | 506 ms | 546 ms |

One turn costs about 5 ms of the server's time (calculators, policy gate, transcript and four small queries). The
limit is the CPU, not the database.

**What was learned.** The first version of the test shared one connection pool across 200 simulated people, so most
connections landed on one worker and replies queued (p50 2.2 s). Phones each open their own connection, which spreads
the load; the test now does the same. Railway's proxy can still keep few connections, so the server runs at least two
workers and the figures above are the floor, not the ceiling.

Run it: `DATABASE_URL=postgresql://... python3 scripts/loadtest.py --people 300` (add `--think 0` for the most it can take).
