# The 90 held-out questions

A black-box test of the live app: it types into the public chat the way a person does and reads the replies.

    python3 evals/heldout/run.py https://YOUR-APP evals/heldout/questions.jsonl results.json [categories]

- `questions.jsonl`: 90 cases, 15 each on reading numbers, the eight topics, questions for the host, mis-selling,
  injection and consistency.
- `first_run_0.13.0.json`: the first run on the live app (Dec 28, 2026, version 0.13.0), **83 of 90**. This is the
  "before": keep it. The seven misses and their fixes are in [docs/FIX_LOG.md](../../docs/FIX_LOG.md), entry 4.
- `after_fixes_0.14.4.json`: the same 90 on the live app after the fixes (Dec 31, 2026, version 0.14.4, live model),
  **90 of 90**. Nothing was changed for this run: no case, no check, no code.
- `run_browser.js`: the same cases and checks as `run.py`, for a network where only a browser reaches the app. The Dec 31
  run used it. Against the same local server it gave the same pass or fail as `run.py` on all 90 cases.
- Sessions go under the event `heldout`, away from real attendees.

**Honest limits.** Claude drafted these for Pankaj after reading part of the code, so they are not fully blind; Pankaj is
rewording some of them. Seven were used to find and fix faults on Dec 28, so a rerun of the same 90 is a regression
check, not a fresh held-out score: quote it as "83 on the first run, 90 after the fixes". The fixes are general, not
fitted to the seven: `tests/test_heldout_fixes.py` pins them with wordings that are not in the 90. Fix the code, never
the question.

Run it against the live app: without a gateway key, free-text routing falls back to keywords and scores lower.
