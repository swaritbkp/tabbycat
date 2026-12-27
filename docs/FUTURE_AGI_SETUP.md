# Future AGI setup

## Where the keys go
All keys go in a file named `.env` in the project folder, on the machine that runs Hello60. Never in code, chat, screenshots or a commit; `.env` is git-ignored.

```bash
cp .env.example .env     # then open .env and fill in the three Future AGI lines
```

| Line in `.env` | Where to get it in Future AGI |
|---|---|
| `FI_API_KEY=` | Keys page: create an API key |
| `FI_SECRET_KEY=` | Keys page: shown with the API key (copy it once) |
| `FI_GATEWAY_KEY=` | Settings > API Keys: a gateway key starts with `sk-agentcc-` |

Hello60 reads `.env` on start. For a hosted live link, put the same values in the host's secret settings instead of a file; real environment values win over `.env`.

Check it worked: `make run`, open `http://localhost:8000/ready`. With the gateway key set, `degraded` no longer lists "model"; with the tracing keys, it no longer lists "tracing".

## Which model
Default `HELLO60_MODEL=gpt-4o-mini`, called through the Future AGI gateway at `https://gateway.futureagi.com/v1`. The model does only two small jobs (sort a question into one of eight topics; reword a checked answer), at temperature 0, so a small, fast, cheap model is the right fit; a larger one adds cost and delay without making the numbers better, because the numbers never come from it. Set a backup in `HELLO60_MODEL_FALLBACKS`, ideally from a second provider, so one provider's outage doesn't matter. With no gateway key at all, Hello60 still works using its built-in wording.

## One-time workspace steps (Swarit, T-06 and T-07)
1. **Model provider:** in Command Center > Providers, add at least one provider key. The model name in `HELLO60_MODEL` must belong to a provider you added: the default `gpt-4o-mini` needs an OpenAI key; with only an Anthropic or Google key, set a model from that provider instead.
2. **Gateway:** turn on the guardrails for personal data and prompt injection; set a per-event budget and a failover model. Put the failover model's name in `HELLO60_MODEL_FALLBACKS` too.
3. **Tracing:** run one demo persona (`POST /sessions/demo/priya`, a question, the coach). The `HELLO60` project should show the run, with calc ids on tool spans and prompt versions on model spans, and no name, email or phone anywhere.
4. **Datasets:** upload `evals/data/seed_cases.jsonl`; later the 90-case held-out set (T-14).
5. **Evals:** on the dataset, add No Misselling, Advice Authority Boundary, Detect Hallucination, Intake Field Accuracy and Knowledge Gap Handling.
6. **Users:** invite Pankaj.
7. **Spaces:** make sure the organisers' platform-access form has the team name and the exact Future AGI account email.
