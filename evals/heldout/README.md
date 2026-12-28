# The 90 held-out questions

A black-box test of the live app: it types into the public chat the way a person does and reads the replies.

    python3 evals/heldout/run.py https://YOUR-APP evals/heldout/questions.jsonl results.json [categories]

- `questions.jsonl`: 90 cases, 15 each on reading numbers, the eight topics, questions for the host, mis-selling,
  injection and consistency.
- `first_run_0.13.0.json`: the first run on the live app (Dec 28, 2026), **83 of 90**. This is the "before": keep it.
- Sessions go under the event `heldout`, away from real attendees.

**Honest limits.** Claude drafted these for Pankaj after reading part of the code, so they are not fully blind; Pankaj is
rewording some of them. Seven were used to find and fix faults on Dec 28, so a rerun of the same 90 is a regression
check, not a fresh held-out score. Quote the first-run score, and a new score only on questions the code hasn't seen.
Fix the code, never the question.

Run it against the live app: without a gateway key, free-text routing falls back to keywords and scores lower.
