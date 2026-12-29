# Hello60 memory service (Omega Memory)

Remembers the five answers a person confirmed (age, spend, saving, savings so far, stop age), only after they say
yes, so a new chat can start from them. Omega Memory (`@future-agi/omega-memory`, pinned to 1.15.3) is the store of
record. Only the Python app calls this service, with a shared token. The Python calculators still do all the maths.

## How it uses Omega Memory
- **Store:** `FileMemoryStore`, sealed at rest with AES-256-GCM (`OMEGA_MEMORY_FILE_KEY`). It refuses to start
  without a key. Keep `MEMORY_DIR` on a volume so the store survives a restart.
- **One person, one owner:** each answer is a `user`-scoped record with a random `ownerId`. Every read for a person
  passes the store's tenant gate with `identity: { ownerId }`, as in cookbook 24 (cross-session user profile).
- **Update:** a changed answer is written as a new record, then the old one is erased, so there is one per answer.
- **Forget:** `verifiablyDeleteMemory` removes the record and its links, scrubs it from the store's operation log and
  re-reads the store to check, as in cookbook 30 (erasure). "Forget me" erases every record, the code included.
- **Return code:** 20 letters (about 90 bits). Only its SHA-256 is stored, with Omega's `expiresAt`. A new code
  replaces the old one. Wrong codes: five per chat per 15 minutes, and 60 a minute across all chats.
- **Expiry:** once a code runs out, an hourly sweep erases that person's answers too, so nothing is left unreachable.
- **Never stored:** names, emails, phones or any free text. The request schema takes the five answers and nothing else.

## API (JSON; every call but /health needs `Authorization: Bearer $MEMORY_SERVICE_TOKEN`)
| Call | Body | Answer |
|---|---|---|
| `GET /health` | | `{ok, store: "omega-memory"}` |
| `POST /v1/facts` | `{person_id?, facts}` | `{person_id, saved}`; a new person when `person_id` is left out |
| `POST /v1/codes` | `{person_id}` | `{code, expires_at}` |
| `POST /v1/recall` | `{code, client}` | `{person_id, facts}`; 404 wrong or expired; 429 too many tries |
| `POST /v1/forget` | `{person_id, slot}` | `{slot, found, verified}` |
| `POST /v1/forget-all` | `{person_id}` | `{erased, verified}` |

`facts` looks like `{"age": {"value": 34}, "spend": {"value": 60000, "period": "month"}}`.

## Run and test
```bash
cd memory-service && npm ci
npm test                 # 18 tests: remember, code, update, forget, isolation, restart, wrong tries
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
| `PORT`, `HOST` | Where it listens; keep it on a private network | 8787, 0.0.0.0 |
