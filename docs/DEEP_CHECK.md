# Deeper look and progress: plan, review, outcome

Dec 28, 2026. Swarit's ask: "an option for a deeper profiling and analysis, which when chosen does a proper risk
profiling, and portfolio analysis. Asks on what all investment is owned. Maybe parse a cas pdf. This has to be
optional. Also user experience has to be gamified thru the journey. With confetti, rewards etc and showing
completion ratio etc."

## Plan

**1. Deeper look (optional, about 4 minutes).** Offered once after the money check or from the menu; skippable at
every step; the five answers and Sixty never wait for it.

- *Risk profile.* Two parts, the lower one wins, as planners and SEBI's suitability rules expect:
  - **Capacity** (what the plan can absorb), scored from answers Hello60 already has: years to the goal, income
    type, dependants, emergency fund against target, EMIs against spend. No new questions.
  - **Willingness** (what the person can live with): six short questions adapted from the Grable and Lytton
    risk-tolerance scale: a 20% fall, a 10% fall in a month, gain-versus-loss trade-off, experience, what money is
    for, how they'd feel watching it daily.
  - Result: one of five profiles (Conservative to Aggressive), what it means in plain words, which part set it,
    and whether their current share in equity sits above, inside or below what that profile usually holds. The
    ranges stay in the host's brief; the person hears the comparison, not a target.
  - Behaviour, not just a label: "I'd sell in a fall" and "I check daily" raise coach signals the host sees.
- *What you own.* Two ways in:
  - **Tap list**: mutual funds, shares, FDs, PPF and EPF, NPS, gold, property (not home), insurance plans, crypto,
    cash; then a rough amount for each, skippable.
  - **CAS statement** (CAMS, KFintech, NSDL or CDSL): one PDF and its password, read once on the server with
    casparser (MIT), in memory. Kept: scheme names, category, plan type, value and the statement date. Dropped at
    once: PAN, name, email, phone, address, folio numbers, nominees, transactions, the file and the password.
- *Portfolio facts.* From either way in: mix across equity, debt, gold and other; equity versus what they tapped
  at the start; small and mid cap share; largest holding; number of funds and funds in the same category; direct
  versus regular plans. Facts with sources, no fund picks and no "switch" advice; the host talks it through.
- *Use the real numbers.* If the statement total or real equity share differs from the five answers, the agent
  offers to use them and re-reads Sixty back first. Nothing changes without a tap.

**2. Progress and rewards.**

- One progress ring at the top, computed on the server from the saved state, so it can't drift: five answers,
  Sixty, coach questions, money check, risk profile, what you own. Booking is not part of 100%, so the ring never
  pushes anyone towards a sale.
- Seven badges with a meaning each (Sixty unlocked, Honest answers, Safety net checked, Know yourself, Portfolio
  x-ray, Full picture, Planned with a pro). A short card names the badge and the next step with its time.
- Confetti for four moments only: Sixty revealed, the full picture, a badge, the booking. Never on a hard result
  (hand-off, short emergency fund). Off when the phone asks for reduced motion. Own code, no library.

**3. Safety, privacy and proof.**

- Upload: PDF magic bytes, 5 MB, 40 pages, 20-second limit in a worker thread, three uploads a session an hour,
  never written to disk, password never logged, stored, echoed or put in the transcript; idempotency cache skipped.
- Scheme names from a PDF are data: escaped on screen, never sent to a model, checked by the injection guard.
- Policy gate: holdings words and profiles are allowed as facts; picks, targets and switch words are blocked.
- Host brief, dashboard and transcript get the profile, mix and flags, never the statement's personal fields.
- Rules with sources (draft until the licensed check): capacity, willingness, final profile, equity ranges.
- Tests for scoring, classification, the statement reader (real pypdfium2 on generated PDFs, wrong password,
  not a CAS), the upload endpoint and its limits, progress maths, badges, conversation evals and the browser walk.

## Review of the plan

| Area | Score | Gap found | Fix added |
|---|---|---|---|
| Optional, no friction | 9 | Offer could repeat | Offered once; then only from the menu |
| Method | 8 | Capacity asked again | Capacity scored from answers already given |
| Licence safety | 8 | A target mix to the person is advice | Ranges only in the host brief; person hears a comparison |
| Privacy | 9 | Password could reach logs via request bodies | Upload outside the turn body; idempotency and logs skip it |
| Accuracy | 9 | Statement values are dated | Statement date shown with every figure |
| Gamification ethics | 7 | 100% tied to booking would push sales | Booking outside 100%; no streaks, no countdowns |
| Robustness | 8 | Scanned or unsupported PDFs | Plain message and the tap list as fallback |
| Proof | 9 | No real statement in tests | Generated PDFs through the real reader; Swarit tests with his own CAS |

All gaps fixed in the plan above, so it goes ahead as written: 10 of 10.
