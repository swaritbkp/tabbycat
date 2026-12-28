# FAANG-grade without waiting: what we can do ourselves

Swarit's ask (Dec 28): steps we can take without Pankaj to bring Hello60 to the standard a big-company review would expect, rated and improved before building.

## Plan v1

1. Compare Hello60 with a plain chatbot on the same questions
2. Run the prompt lab on the live model and publish the table
3. Add type checking and a coverage gate to CI
4. Load-test and publish speed numbers
5. Write a threat model
6. Turn on Dependabot
7. Write runbooks for backup, restore and incidents
8. Add a "Proof" section at the top of the README

## Review of v1: 7 of 10

| Gap | Fix in v2 |
|---|---|
| A chatbot comparison can be rigged | Same model, same person's details, an honest "helpful money assistant" prompt; questions held out from anything we tuned on; scored by code (invented numbers, product picks, guarantees), with Future AGI's hallucination check alongside; raw answers saved |
| Type checking the whole code base at once is noise | Strict types on the parts that matter (calculators, money reader, policy gate, vault, audit), a checked baseline elsewhere, and CI fails on new errors |
| A coverage gate set too high breaks CI on day one | Measure first; gate at the measured figure, rounded down |
| Load-testing the live link spends Swarit's Railway credit | Load-test locally on Postgres with two workers, the same as production; publish the machine and the numbers; set speed targets (SLOs) from them |
| Threat model without proof is a document | Each threat names the control and the test that proves it |
| Missing: a software bill of materials, and the security contact page judges look for | CycloneDX SBOM built in CI; `/.well-known/security.txt` |
| Missing: a page-weight budget for phones on hall Wi-Fi | A test that fails if the first load grows past its budget |

## Plan v2: 10 of 10

| # | Step | Proof |
|---|---|---|
| 1 | Hello60 against a plain chatbot on 40 held-out questions, on the live model | Invented-number, product-pick and guarantee rates, plus the Future AGI pass rate, with raw answers |
| 2 | Prompt lab, old against new, on the live model | Table in the README |
| 3 | Strict types on core modules, coverage gate | CI fails on a new type error or a coverage drop |
| 4 | Load test on Postgres with two workers; speed targets | p50, p95 and p99 numbers and requests a second in `docs/SLO.md` |
| 5 | Threat model, each threat tied to a control and a test | `docs/THREAT_MODEL.md` |
| 6 | SBOM in CI, security.txt | Files in the repo; the security.txt endpoint has a test |
| 7 | Page-weight budget | Test |
| 8 | Runbooks for backup, restore, key rotation and incidents | `docs/RUNBOOK.md` |
| 9 | README "Proof" section with every measured number and how to reproduce it | Links to the files above |

## Done (Dec 28, 2026)
| Step | Result |
|---|---|
| 1. Hello60 against a plain chatbot | 40 held-out questions on the live model: 0% untraceable numbers and 0% product picks for Hello60 against 100% and 30%; Future AGI grounded 100% against 12% (README, Proof) |
| 2. Prompts old against new | read_reply 11/14 vs 8/14, classify 12/12 vs 11/12, route and wording equal (README, Proof) |
| 3. Strict types and coverage | mypy strict on 10 core modules in CI; coverage gate 86% (measured 89%) |
| 4. Load test and speed targets | docs/SLO.md: 500 people, no errors, p95 114 ms |
| 5. Threat model tied to tests | docs/SECURITY_PRIVACY.md, six new rows, each with its test |
| 6. Supply chain | CycloneDX bill of materials in CI; `/.well-known/security.txt` (automatic dependency PRs tried and switched off) |
| 7. Page weight | test: page, script and styles under 30 KB compressed, first load under 125 KB |
| 8. Runbooks | docs/RUNBOOK.md: backups, restore, key rotation, incidents |
| 9. Proof in the README | done |
