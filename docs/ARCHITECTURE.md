# Architecture

## Principles
- **Code decides, the model words.** Calculators make every number, the rules library holds every fact, and code makes every routing decision. The model only sorts a question into a topic and rewords a checked answer, and both have deterministic fallbacks.
- **One flow for every host.** The host profile changes wording, labels, disclaimers and what may be shown, nothing else.
- **Everything cited.** Calc ids from `hello60/calc.py`, rule ids from `rules/rules.yaml`, knowledge ids from `knowledge/library.yaml`.
- **Degrade, don't fail.** Without the gateway, the model, tracing or email, Hello60 still answers from code. Without storage it says "try again" with a 503 and a request id.

## Components
```mermaid
flowchart TB
  subgraph Edge
    RL[RequestLog: request id, JSON log] --> AL[AbuseLimits: size, rates] --> ID[Idempotency keys]
  end
  ID --> APP[FastAPI routes]
  WEB[web.py + static/: thin phone client] --> TURN[agent/loop.py: POST /turn]
  TURN --> NLU[agent/nlu.py: one reader] & STATE[agent/state.py: stages and moves]
  TURN --> TOOLS[agent/tools.py: traced tools] --> SVC[service.py: one implementation per step]
  TURN --> POL[agent/policy.py: grounding, licence, promises, privacy]
  APP --> SVC
  SVC --> MP[money.py: parse and read back]
  APP --> EN[engine.py + calc.py: every number, calc ids]
  APP --> TP[topics.py: chip, injection check, classify, compose]
  TP --> LLM[llm.py: timeouts, retry, fallback models, breaker, budget, output guard]
  LLM --> GW[(Future AGI gateway)]
  APP --> SL[second_look.py: money check]
  APP --> CO[coach.py: signals, one question at a time]
  CO --> KN[knowledge/planning.yaml + library.yaml]
  APP --> BR[brief.py: six steps, points by area]
  BR --> RU[rules/rules.yaml]
  APP --> DB[dashboard.py: read, edit, approve]
  DB --> FU[followup.py: email + .ics]
  APP --> ST[(store.py memory / pgstore.py Postgres)]
  APP -.-> TR[tracing.py: traceAI spans]
```

| Module | Job |
|---|---|
| `agent/` | The agent: `loop.py` (turn loop, handlers, transcript), `nlu.py` (one reader for everything typed), `state.py` (stages and moves), `tools.py` (traced tools), `policy.py` (the gate every reply passes), `render.py` and `copy.py` (copy without digits, filled with sourced values) |
| `service.py` | One implementation of each step, shared by the agent's tools and the REST endpoints |
| `metrics.py` | Prometheus counters and the turn-time histogram behind `GET /metrics` |
| `money.py` | Reads "1.5L", "dedh lakh", "18 LPA"; asks when a number is ambiguous |
| `calc.py`, `engine.py` | Sixty ranges, freedom age, gap, cash, cover, inflation; each returns a calc id |
| `topics.py` | Eight topics: general part from rules, personal part from calculators, host part |
| `llm.py` | The only place that calls a model; all reliability and guard logic lives here |
| `coach.py` | Planning signals from calculator outputs; next question; knowledge points for the brief |
| `brief.py` | The host's brief on the six planning steps |
| `dashboard.py` | Host sign-in, edit with checks, approve and send |
| `limits.py`, `obs.py` | Abuse limits; request ids, logs, idempotency, error envelopes |
| `config_check.py` | Typed validation of every YAML file with cross-references; the app will not start on a bad file |
| `store.py`, `pgstore.py` | One `Repo` interface; in-memory or Postgres |
| `web.py`, `static/` | Phone side: one chat page with a JSON boot block, plain JS (`app.js`, a thin client that draws what `/turn` returns and reads nothing itself), CSS and a self-hosted font; strict security headers |

## Attendee sequence
1. `POST /sessions` → random session id; consent recorded.
2. `POST /sessions/{id}/answers` → read-back lines; an ambiguous number asks "Did you mean ₹1,500 or ₹1,50,000?".
3. `POST /sessions/{id}/confirm` → Sixty ranges in today's rupees, freedom age range.
4. `POST /sessions/{id}/question` (repeatable) → three-part answer, or "for your host".
5. `POST /sessions/{id}/second-look` → keep, review, ask items.
6. `GET /sessions/{id}/next-question` and `POST /sessions/{id}/discovery` → up to three open questions.
7. `POST /sessions/{id}/booking` or `/email` → brief drafted.
8. Host reads, edits and approves → email with disclaimers and calendar file.
9. `DELETE /sessions/{id}` → the person's data removed (DPDP).

## Data model
`db/schema.sql`: a session is one JSON document; `contacts` is the only table with personal data; deleting a session cascades to its contact, booking and briefs; `bookings.slot` is unique, so two servers can't double-book; `consent_log` keeps session id, purpose, action and time only.

## Reliability and scale
- Stateless API; sessions in Postgres. A talk of 300 people is roughly 2,000 requests in 10 minutes. The load test starts a real server in its own process and sends 120 journeys from 24 threads at once (600 requests); every answer must be 200, and the wait per request must stay under 250 ms at the 95th percentile and 200 ms at the median. Postgres uses a connection pool (`HELLO60_DB_POOL_MAX`, default 10).
- Model calls: 3 s connect, 8 s read, one retry, fallback models, breaker after 3 failures for 60 s, 20 calls per person. The failure tests feed random timeouts, 503s and junk output and check every answer still comes back clean.
- In-memory counters (rate limits, breaker, idempotency) are per server and bounded in size. With several servers, move them to Redis; booking stays safe because the slot is unique in Postgres.
- `/health` for liveness, `/ready` for readiness (config and storage), with optional parts reported as degraded.
