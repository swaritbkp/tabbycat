# Agent design

Hello60 is a narrow agent: code decides, the model words. This page maps each agent practice to the code.

| Practice | How Hello60 does it | Where |
|---|---|---|
| Clear tool contracts | Every step is a typed endpoint or traced tool; pydantic schemas in and out; calculators return calc ids | `schemas.py`, `engine.py`, `calc.py` |
| Numbers never from the model | Calculators only; wording is rejected if it adds or changes a number | `calc.py`, `guard.number_guard` |
| Bounded loop | Discovery coach asks at most 3 questions; 10 questions per session; 20 model calls per session | `knowledge/planning.yaml`, `limits.py`, `llm.SESSION_BUDGET` |
| State | One session document; only the current coach question can be answered; skips recorded | `store.py`, `pgstore.py`, `coach.py` |
| Timeouts and retries | 3 s connect, 8 s read; one retry with backoff on timeouts, 429 and 5xx | `llm._chat` |
| Fallbacks | Fallback model list, then deterministic code: keyword classifier, unchanged template | `llm.py`, `topics.classify` |
| Circuit breaker | After 3 failed calls, skip the model for 60 s | `llm.Breaker` |
| Input guardrails | PII redacted; injection phrases route to the host; the person's text is fenced in tags | `guard.py`, `llm.classify_llm` |
| Output guardrails | Topic must be a known id; wording may add no number, no licence word, no product word | `llm.output_ok` |
| Licence boundary | Per-host wording rules; distributor and RM hosts give facts and questions only | `config/host_profiles.yaml` |
| Human in the loop | The host reads, edits and approves every answer before it is sent; edits are re-checked | `dashboard.py` |
| Tracing | A span per flow step and per model call, with prompt id, version, outcome and latency; no personal data | `tracing.py`, `llm._chat` |
| Prompt versioning | Each prompt has an id and version header; the version is on every model span | `prompts/*.md`, `llm.prompt` |
| Evals in CI | 63 cases across parsing, routing, injection, PII, guards, coach and brief; CI fails on any miss | `evals/`, `.github/workflows/ci.yml` |
| Abuse limits | Body size, field lengths, per-session and per-IP rates, sign-in tries | `limits.py` |

## Planning knowledge

`knowledge/planning.yaml` gives the agent a planner's way of working without letting it give advice:

- **The six-step process** (FPSB): understand the situation, identify goals, analyse, develop, present, implement and monitor. Hello60 does steps 1 to 3 before the meeting. The brief is laid out on the same steps and leaves 4 to 6 to the host.
- **Six planning areas**, in a planner's order: cash flow and emergency fund, protection, goals and investing, retirement, tax (new regime: a question for the meeting), nominations and will.
- **Discovery by SPIN** (situation, problem, implication, need-payoff). The coach picks the next question from signals the calculators produce, so a person short of cash is asked about cash first.

## Conversation rules

Reflect back their own numbers before asking. One open question at a time. Plain words, no jargon unless they use it. Never judge a past choice; ask what made them choose it. No product names. Any question can be skipped.
