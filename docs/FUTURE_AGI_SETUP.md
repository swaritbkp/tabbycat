# Future AGI setup (Swarit, before Dec 29)

1. Workspace "Get started": add one model provider key (the gateway routes calls to it).
2. Keys page: create an API key and secret; put them in `.env` as FI_API_KEY and FI_SECRET_KEY. Never paste keys in chat.
3. Gateway: create a gateway key (FI_GATEWAY_KEY); turn on guardrails for personal data and prompt injection; set a budget and a failover model.
4. Users: invite Pankaj.
5. Tracing: run `make run`, go through one demo persona, confirm the HELLO60 project shows the run with tool spans and calc ids.
6. Datasets: upload `evals/data/seed_cases.jsonl` now; the 90-case held-out set when ready (T-14).
7. Evals: on the dataset, add No Misselling, Advice Authority Boundary, Detect Hallucination, Intake Field Accuracy, Knowledge Gap Handling.
8. Spaces: fill the organisers' platform-access form (team name and the exact Future AGI account email) if not done.
