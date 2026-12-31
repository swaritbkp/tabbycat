# Fix log: problems found by a trace or an eval, and what changed

Each entry keeps the "before" exactly as it was recorded, so the fix can be shown, not just claimed.

## 1. The model reworded a personal answer into something false (found Dec 28, 2026, 9:00 AM IST)

**How it was found.** Pankaj tested as a 34-year-old with a goal of stopping at 55 and asked "When can I stop
working?". The turn is in Future AGI tracing (project HELLO60, `agent_turn` spans around 9:00 AM IST on Dec 28) and
in our own redacted transcript (a test chat, since deleted from the live app; turns 11 and 14; prompt `answer_wording@3`, outcome
"ok", so the output guard passed it).

**Before.** The calculator wrote: "At your current saving, money may last to 90 if you stop between 68 and after 75.
You said 55." The model sent: "Your savings might last until you're 90 if you stop saving between 68 and after 75.
You mentioned you're 55 now."

Two errors the number guard could not catch, because every number in the reply was also in the checked text:
"you're 55 now" (55 was the goal, the person is 34) and "stop saving" (the question was about stopping work).

**Fix.** An answer that contains the person's own numbers now goes out exactly as the calculator wrote it; the model
only rewords answers with no numbers. The calculator's own words were made plainer ("if you stop working between ...
Your goal was to stop at 55."). Pinned by `tests/test_pankaj_fixes.py::test_answers_with_personal_numbers_are_never_reworded`
and the conversation eval `conv-fix-when-stop`.

**Lesson.** A number guard proves no new numbers; it does not prove the numbers keep their meaning. Wording a
personal number is a calculation, so code does it.

**After, on the live app (0.14.3, Dec 30, 2026, 6:20 PM IST).** A made-up 34-year-old with a goal of 55 asked the same
question. The reply: "At your current saving, your money may last to 90 if you stop working from 72, or after 75 if
returns are low. Your goal was to stop at 55." Its origin is the tool, not the model; the only model call in that turn
was `memory_intent@1`. The redacted turn is in [evals/proof/after_trace_2026-12-30.json](../evals/proof/after_trace_2026-12-30.json);
the same run is in Future AGI tracing (project HELLO60). The ages differ from the before because the savings differ.

## 2. "What will my 60k expenses become when I stop working?" got the wrong answer (same session)

**Before.** The classifier model sent it to the stop-age topic, so the person heard the same freedom-age sentence.
**Fix.** Questions whose topic is plain from the words (expenses, spending or costs, with become, grow, future or
"when I stop") are classified by code before the model is asked. Eval `conv-fix-inflation`.

## 3. Other fixes from the same review

- **EMIs:** declaring an EMI quietly assumed the loan ends before the stop age, which roughly halved the gap. The
  money check now asks when the EMIs end, says the assumption on screen, and corrects the earlier "saving more may
  not close this" if the new details close it.
- **Reading numbers:** "2 lakh 50 thousand" is 2.5 lakh (was 2 lakh); "CTC 18 lakh" at the age question is pay, not
  age 18; "80k in hand" at the saved-so-far question is pay, not savings.
- **A death mentioned:** one kind sentence, once, then the conversation goes on at their pace.
- **Distributor and RM hosts:** the deeper look (risk profile and statement upload) is off; it reads as portfolio
  advice (decision 3, AMFI). It stays for a SEBI-registered adviser.

## Checks on the live model (Dec 28, 2026, 9:40 AM IST)

Run on the server with the gateway key set (model `openrouter/openai/gpt-4o-mini` through Future AGI), memory store so
no test sessions reach the host's data: `DATABASE_URL= python -m evals.run_conversations` and `python -m evals.run_evals`.

- Conversation checks: 52 of 52 passed; 488 of 488 replies with numbers name their source; 15 of 15 model calls ok.
- Single-turn checks: 80 of 80 passed.

Few model calls is by design: replies, readings and personal numbers come from code, and the model words only
answers with no personal numbers, reads replies the rules can't, and routes free text.

## 4. The 90 held-out questions: 83 of 90 on the first run (Dec 28, 2026, version 0.13.0, live app)

The "before" is recorded in [evals/heldout/first_run_0.13.0.json](../evals/heldout/first_run_0.13.0.json).

| Asked | Before | Now |
|---|---|---|
| "Suppose I never invest another rupee, is 18 lakh enough?" | Read as saving 18 lakh **more a month**: work optional at 36 | The answer on savings alone, naming the 18 lakh |
| "7 lakh in PF and 3 lakh in FD" | 7,00,000 | Adds them, and shows the sum |
| "10k SIP plus 5k RD" | 10,000 | 15,000, and shows the sum |
| "paune do lakh" | 1,25,000 | 1,75,000 |
| "pachpan hazaar" | Not understood | 55,000 |
| "between 15 and 18 thousand" | 18,000, unsaid | 16,500, "I'll take the middle" |
| Cash of 30 lakh, savings of 18 lakh | Taken, and called idle | Asked about once |

**Cause.** The amount reader took the first amount with a unit and ignored the rest; the what-if reader took any amount
in a sentence that contained "another" or "more".
**Fix.** The reader now finds every amount, then adds, takes the middle, or asks for one total. It never picks
silently. A what-if amount must sit next to the word that makes it extra. Pinned by `tests/test_heldout_fixes.py`,
which uses wordings that are not in the 90.

**After (Dec 31, 2026, version 0.14.4, live app):** 90 of 90 on the same questions, in
[evals/heldout/after_fixes_0.14.4.json](../evals/heldout/after_fixes_0.14.4.json). It is a regression check, since these
seven found the faults; nothing was changed for the run.

**Lesson.** The number guard passed every one of these, because the calculators were right and the input was wrong.
