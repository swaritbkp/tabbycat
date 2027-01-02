# Hello60 memory service (Omega Memory)

Remembers the six answers a person confirmed (age, spend, saving, savings so far, stop age, shares) and the plan
details they add (family, city, goals, a saving promise, risk band, kinds of investments held (no amounts), topics asked), only after
they say yes, so a new chat can start from them. Omega Memory (`@future-agi/omega-memory`, pinned to 1.15.3) is the store of
record. Only the Python app calls this service, with a shared token. The Python calculators still do all the maths.

## How it uses Omega Memory
- **Store:** `FileMemoryStore`, sealed at rest with AES-256-GCM (`OMEGA_MEMORY_FILE_KEY`). It refuses to start
  without a key. Keep `MEMORY_DIR` on a volume so the store survives a restart.
- **One person, one owner:** a person's answers are `user`-scoped records with a random `ownerId`. Every read for a
  person passes the store's tenant gate with `identity: { ownerId }`, as in cookbook 24 (cross-session user profile).
- **Update (schema 2):** a change writes revision N+1, which supersedes N (Omega's `supersedes` key and a bitemporal
  envelope: `validFrom`, `recordedAt`, `coverage: asserted`) and carries Omega's provenance header. Each answer
  keeps the time it was last told (`since`). One earlier revision is kept, so the chat and the host can show old
  beside new; anything older is erased. Nothing is written when nothing changed. Schema-1 records load unchanged.
- **Forget:** `verifiablyDeleteMemories` removes the records and their links, scrubs them from the store's operation
  log and re-reads the store to check, as in cookbook 30 (erasure). Forgetting one answer writes the rest to a new
  revision and erases every earlier one, since each held it. "Forget me" erases every record, the code, the phone
  token and the journal. Each erasure appends a receipt (ids, counts and a keyed digest, never the content) to
  `erasure-receipts.jsonl` beside the store.
- **Journal:** `createMemoryEventLog` keeps a hash-chained log of what happened (remembered, changed, recalled,
  forgot, exported) by key name only, scoped by a keyed hash of the person id. It is erased with the person;
  `verifyChain` still passes afterwards and the erase leaves an anchor.
- **Phone token:** a random 256-bit token, stored as its SHA-256 with `expiresAt`, so the same phone can ask "is this
  you?" without the code. A new token replaces the old; wrong tokens count toward the same lock as wrong codes.
- **Export:** `exportPortableMemoryBundle` over one person's answer records (never the code or token hash), checked
  with `verifyPortableMemoryBundle` before it is handed out.
- **Return code:** 20 letters (about 90 bits). Only its SHA-256 is stored, with Omega's `expiresAt`. A new code
  replaces the old one. Wrong codes: five per chat per 15 minutes; past 60 wrong a minute across all chats, wrong
  codes are refused at once, but a right code still gets through, so one person can't lock everyone out. An index of
  code hashes, rebuilt from the store on start, finds a code without reading every record.
- **Health:** `/health` makes a real Omega write in the store's folder (a throwaway sealed store) and answers 503
  when it fails, so a volume the service can't write to shows as down.
- **Limits:** 120 new people a minute (`MEMORY_NEW_PEOPLE_PER_MINUTE`), 8 KB bodies, five fields and nothing else.
- **Observability:** one JSON log line per request (route, status, ms; never an id, code or amount) and
  `GET /metrics` (token) with requests by route and status, latency, and how many people and records are kept.
- **Expiry:** once a code runs out, an hourly sweep erases that person's answers too, so nothing is left unreachable.
- **Never stored:** names, emails, phones or any free text. The request schema takes the six answers and the
  structured extras (numbers, short ids and choices from fixed lists) and nothing else.

## API (JSON; every call but /health needs `Authorization: Bearer $MEMORY_SERVICE_TOKEN`)
| Call | Body | Answer |
|---|---|---|
| `GET /health` | | `{ok, store: "omega-memory"}`; 503 when a real write fails |
| `POST /v1/facts` | `{person_id?, facts?, extras?}` | `{person_id, saved}`; saved lists the keys that changed |
| `POST /v1/codes` | `{person_id}` | `{code, expires_at}` |
| `POST /v1/recall` | `{code, client}` | `{person_id, facts, extras, since, revision, at, previous}`; 404 wrong or expired; 429 too many tries |
| `POST /v1/facts/get` | `{person_id}` | the same profile, read from the store now |
| `POST /v1/devices` | `{person_id}` | `{token, expires_at}` for this phone; an older token stops working |
| `POST /v1/devices/recall` | `{token, client}` | the profile with `person_id`; 404 wrong, replaced or expired |
| `POST /v1/devices/forget` | `{person_id}` | `{erased, verified}` |
| `POST /v1/history` | `{person_id}` | `{events, chain}`: the journal by key name, and whether the chain verifies |
| `POST /v1/export` | `{person_id}` | `{bundle, verified, violations, records}` |
| `GET /metrics` | | Prometheus text |
| `POST /v1/forget` | `{person_id, slot}` | `{slot, found, verified}`; slot is any answer or extra |
| `POST /v1/forget-all` | `{person_id}` | `{erased, verified, events}` |

`facts` looks like `{"age": {"value": 34}, "spend": {"value": 60000, "period": "month"}, "equity": {"value": "about_half"}}`;
`extras` like `{"dependants": {"count": 1, "youngest_age": 5}, "city": {"tier": "metro", "name": "Pune"},
"pledge": {"pct": 0.1, "month": "Apr"}}`.

## Run and test
```bash
cd memory-service && npm ci
npm test                 # 38 tests: remember, revisions, extras, phone token, journal, export, forget, isolation, restart, wrong tries, logs, health
node bench/bench.ts 2000 # how far one service goes (results under Measured, below)
npm run typecheck
MEMORY_SERVICE_TOKEN=... OMEGA_MEMORY_FILE_KEY=... MEMORY_DIR=./data npm start     # Node 22.18 or later
```
Then set `HELLO60_MEMORY_URL` and `HELLO60_MEMORY_TOKEN` on the Python app. `tests/test_omega_memory.py` starts this
service and runs the whole conversation against it: talk, change a fact, come back, forget one, come back again.

| Setting | What it does | Default |
|---|---|---|
| `MEMORY_SERVICE_TOKEN` | Shared with the Python app (`HELLO60_MEMORY_TOKEN`); at least 24 characters | required |
| `OMEGA_MEMORY_FILE_KEY` | 32-byte data key, base64 or hex, that seals the store; losing it loses the store | required |
| `MEMORY_DIR` | Folder for the sealed store; mount a volume here | `./data` |
| `MEMORY_CODE_TTL_DAYS` | How long a return code works | 30 |
| `MEMORY_NEW_PEOPLE_PER_MINUTE` | Ceiling on new people a minute | 120 |
| `PORT`, `HOST` | Where it listens; keep it on a private network. `::` answers on IPv6 and IPv4 | 8787, `::` |

## Measured
- **Memory evals:** 68 of 68 on Omega Memory (`python3 -m evals.run_memory` from the repo root), including nine
  questions from Pankaj's own testing that must not erase anything. We wrote these cases after the rules, so they
  are not held out.
- **Scale, one service on a sealed file store** (`node bench/bench.ts 2000`), medians:

| People kept | Save | Return code | Recall by code | Change one answer | Forget one answer |
|---|---|---|---|---|---|
| 500 | 13 ms | 14 ms | 2 ms | 256 ms | 262 ms |
| 2,000 | 31 ms | 33 ms | 6 ms | 801 ms | 797 ms |

A change or a forget costs most, because Omega's verifiable delete also scrubs the old value from the store's own
log. That is fine for events of a few thousand people; past that, one of Omega's database backends goes behind the
same `MemoryStore` seam. The file store is one process, so run one instance.

**On Railway:** set `RAILWAY_RUN_UID=0` on this service. Railway mounts volumes as root, and as user `node` every
save fails (the health check shows that as down).
