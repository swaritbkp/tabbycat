# Submission checklist (closes Jan 7, 11:59 PM IST; aim for noon)

Required on the Spaces form
- [ ] Problem statement: Real business problems (already saved on the Spaces Team tab, Dec 31; the form asks again)
- [ ] Track: Best agent that remembers (only on the submission form)
- [ ] Problem description: problem, who it is for, how the agent solves it (from README "Problem")
- [ ] Project name: Hello60
- [ ] Public GitHub repo with README and setup steps (no keys, no real personal data; the repo is private until then)

Optional, but we submit all
- [ ] Demo video, up to 3 minutes, viewable by link (follows docs/DEMO_SCRIPT.md)
- [ ] Live link with demo personas preloaded (Dockerfile ready; see docs/RUNBOOK.md, Putting it online)
- [ ] Slides (5 at most)

Judging and bonus evidence in the README
- [ ] Hallucination paragraph: how numbers, facts and routing avoid making things up
- [x] Trace of one turn and Future AGI eval runs (screenshots in docs/screenshots/future-agi/, Dec 31)
- [ ] Eval scores on the 90-case held-out set: Hello60 vs plain chatbot (`make baseline`, then `make datasets` writes the upload files)
- [ ] The one fix: failing case, change, before and after
- [ ] Future AGI pieces used and why (tracing, evals and datasets, knowledge base and prompts, gateway and guardrails, experiment)
- [ ] Screenshots: the conversation (read-back, Sixty card, coach, money check, booking), host brief, trace, eval table

Housekeeping
- [ ] Organisers' platform-access form filled with the Future AGI account email
- [ ] All rules in rules/rules.yaml verified or removed
- [ ] `make ci` green on main, and `make ui` walks the whole conversation on the live link
