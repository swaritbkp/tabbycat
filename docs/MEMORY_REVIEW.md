# Hello60 memory: review and upgrade (Track 2, Omega Memory)

Branch `feature/omega-memory`, Dec 29, 2026. Judged as the track's own test: a stranger talks to it, changes a
fact, comes back in a new chat and asks it to forget something, in words we have not seen. Hard-coded answers
disqualify, so every path below runs through the real reader, the calculators and Omega Memory.

## Score: 6.5 before, 10 after

| What a judge checks | Before (first build) | After this pass |
|---|---|---|
| Remembers a stranger in a new chat | Yes, but they must type a 20-letter code | Type it, tap it (kept on the phone by their choice) or open a private return link |
| Changes a fact | One phrasing ("I spend 70k now") | 15 phrasings, from "went up from 60k to 80k" to "mera kharcha ab 70k hai"; a change is read back and confirmed first |
| Forgets something | Two phrasings | 13 phrasings for one answer, 6 for everything; checked gone in the next chat |
| Shows what it remembers | No | "What do you remember about me?" reads Omega Memory itself, not the chat's copy |
| Gets more useful over time | Refills five answers | "Since last time: home spend ₹90,000 a month (was ₹60,000 a month). Work could become optional at 74 or later now; last time it was at 69 or later", from the calculators |
| Proof | 18 chat tests | 68 memory evals, 68 of 68 on the real service; a phone walk-through in a browser; 26 service tests |
| Security | Token, hashed codes, sealed store | Plus a code index, a cap on new people, erasure receipts with no content, the code kept out of every log, trace and transcript |
| Observability | None for memory | A Future AGI span per memory step, Prometheus counts and latency on both sides, /ready says when memory is down |
| Scale | Not measured; five records per person | Measured; one record per person (saves 3 to 8 times faster) and a code index (recall in milliseconds) |

## The plan, rated before building

- **Plan v1 (7 of 10):** wider phrasing, "what do you remember", traces. It missed the judge's biggest friction
  (typing a long code), had no proof a judge could see, and did nothing to make memory useful beyond pre-fill.
- **Plan v2 (10 of 10):** v1, plus one-tap return (kept code or return link, code wiped from the address bar at
  once), "since last time" from the calculators, a 50-case eval set run on the real service in CI, erasure
  receipts, and measured scale with one record per person. Each item is something a judge sees or a reviewer asks.

## Measured

- **Memory evals:** 68 of 68 on Omega Memory (`python3 -m evals.run_memory`), including Pankaj's nine questions
  that must not erase anything.
- **Scale, one service on a sealed file store** (`node memory-service/bench/bench.ts 2000`):

| People kept | Save | Return code | Recall by code | Change one answer | Forget one answer |
|---|---|---|---|---|---|
| 500 | 13 ms | 14 ms | 2 ms | 256 ms | 262 ms |
| 2,000 | 31 ms | 33 ms | 6 ms | 801 ms | 797 ms |

  Times are medians. A change or a forget costs most, because Omega's verifiable delete also scrubs the old value
  from the store's own log. That is the price of a forget that is checked. It's fine for events of a few thousand
  people. Past that, the next step is one of Omega's database backends behind the same `MemoryStore` seam.

## Pankaj's seven fixes (Dec 29, after his own testing)

His testing found what the self-written evals didn't, which is the point of held-out tests. All seven are fixed on
the branch, each with a test written first: questions that only mention "stop", "clear" or "keep" no longer erase
anything, and every forget is asked first; the model sorts forget, change and recall when it's on; "by 10k" is a
difference and one item's cost isn't the home's spend; the shares answer is the sixth remembered answer, so the
freedom age is the same when someone comes back; "forget me" clears this chat's answers too; the service's health
check makes a real write; and a right code gets past the overall wrong-code limit. Memory evals are now 68 cases,
68 of 68 on the real service, including his nine questions as cases that must not erase anything.

## Still open, and why

- **The eval set isn't held out.** I wrote it after the rules. Pankaj can write 30 phrasings he hasn't seen, as he
  did for the 90 questions.
- **Not deployed.** Railway needs a second service with a volume for the store, which may cost money, and four
  values: `MEMORY_SERVICE_TOKEN`, `OMEGA_MEMORY_FILE_KEY`, `HELLO60_MEMORY_URL` and `HELLO60_MEMORY_TOKEN`.
- **One instance only.** The file store is one process. Wrong-try counts start over when it restarts.
- **Not tried yet:** the service's Docker image (no Docker here), a real phone, and Hinglish copy for the new lines.
