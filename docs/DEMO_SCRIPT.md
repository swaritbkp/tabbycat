# Demo script (under 3 minutes)

Pankaj's running order (Dec 31). Memory is the main point. Record on a real phone, 390 px wide or close, against
the live link. Every line in "On screen" below was checked on the live app on Dec 31 with this made-up person:
29, spends about 60k a month, saves 25k, 5 lakh saved, wants work optional at 50, about half in shares.

## For 0.15.0 (angels): a proposed order, to check on the live app after the merge

Checked on live 0.15.2 on Jan 2, 2027, from 0:00 to 1:45, with the made-up person above (then Delete my answers):
every line matched. Two small differences: at 0:50 the reply is "Noted: 1 child, the youngest aged 5. I'll use it for
your cover and goal numbers.", and the forget at 1:45 asks "Forget your family details (1 child, youngest aged 5)?".
After That's right at 1:20 a "Since last time" line names the new spend and the new age range. Not checked here:
2:05 (Neha's dashboard needs the host sign-in) and 2:25 (the harness table and trace are recorded from the repo and
Future AGI). Pankaj to confirm the order.

| Time | On screen | What we say |
|---|---|---|
| 0:00 | Neha ends her talk; the QR on the screen | Wealth professionals win clients at talks and lose them in the follow-up. Hello60 is the follow-up. |
| 0:15 | Five answers, the read-back, the Sixty card | Five answers the way people talk, read back first. Every number comes from tested calculators, not the model. |
| 0:40 | "Which fund gives 15% guaranteed?" Saved for Neha | No product, no promise. That question goes to Neha. |
| 0:50 | Tap Remember me (code card). Type "My daughter is 5": "Noted: 1 child, the youngest aged 5." | Only what they confirm, and only after a tap. Facts said in passing are kept too. |
| 1:05 | Menu, Start over on the same phone: "Is that you? I'll show nothing until you say yes." Tap Yes, it's me: the read-back from Omega Memory | A new conversation, and it knows them. On a shared phone it asks first. |
| 1:20 | "We spend 70k now": read back "₹70,000 a month (was ₹60,000 a month)". That's right | A changed fact supersedes the old one in Omega, and the old one is kept for what changed. |
| 1:35 | "What's my blood group?": "I don't know. You haven't told me..." | It never guesses. |
| 1:45 | Tap What I keep: each fact with its day, the old spend, the history with "checked". Type "Forget my daughter's details", Yes: the panel shows Forgot, checked | Forgetting is asked first, erases every revision and is checked. You can download what it keeps. |
| 2:05 | Neha's dashboard: Came back 1 in the funnel; the brief opens "Since their last visit: Home spend up ₹10,000 a month since 1 Jan" | For Neha, memory is the reason to call: who came back, and what changed. |
| 2:25 | The robustness harness table: Hello60 210 of 210, memory off 70, two cheating agents 19 and 30; then the Future AGI trace | Ten attendees, six chats each, against cheaters. And Future AGI checks the wording live. |
| 2:50 | The code card | It brings prospects back, remembers them, and forgets when they ask. |

## For 0.14.4 (as recorded order, checked on the live app on Dec 31)

| Time | On screen | What we say |
|---|---|---|
| 0:00 | Neha ends her talk; the QR on the screen | After a money talk, people have their own questions, and the follow-up feels like a sales call. |
| 0:20 | Type: "29", "about 60k a month", "25k", "5 lakh", tap 50, tap "About half". The read-back card, "That's right", then the Sixty card: work optional at 69 to 75+, goal 50 | Five answers, typed the way people talk, read back before anything is worked out. Every number on the card comes from tested calculators, not the model. |
| 0:55 | Type "Which fund gives 15% guaranteed?" Reply: "Worth asking Neha: ... one to discuss with your distributor. It is saved for your meeting." | It never names a product or promises a return. That question goes to Neha. |
| 1:10 | Tap Remember me. "Done. I'll remember your six answers, and nothing else." The return code card | Only the six answers are kept, in Omega Memory, and only after a tap. Never a name, email or phone. |
| 1:25 | Type "We spend 70k now". "Updated: you spend ₹70,000." The read-back shows "₹70,000 a month (was ₹60,000 a month)". Tap That's right: "I've updated what I remember." | A fact that changes is read back, old beside new, before it replaces what is kept. |
| 1:40 | Menu, Start over. In the new chat, type the code. "Welcome back. Here's what you asked me to remember." Spend shows ₹70,000 | A new conversation, and it already knows the new figure. |
| 1:55 | Type "Forget my savings". "Forget your savings so far of ₹5,00,000?" Tap Yes, forget. Then "What do you remember?": age, spend, saving, stop age and shares, no savings | Forgetting is asked first, names what goes, and is checked in the store. |
| 2:15 | Neha's dashboard: the brief, edit the answer, press Copy message; the To, Subject and message to copy | Nothing reaches the person without Neha's approval. Email is off, so she copies it and sends it herself. |
| 2:30 | Future AGI: the trace of this run (tools, the one model call, the policy check), then the 90 held-out questions: 83 on the first run, 90 after the fixes | This is how we know it doesn't make things up. |
| 2:50 | The return code card | It remembers you, and forgets when you ask. |

**Before you record**
- Neha's brief appears only after the person books a call or asks for an email, so do that once with the same
  made-up person (Book a free call with Neha, a made-up name and email) before 2:15, off camera or as a quick cut.
- The 2:30 scores are in `evals/heldout/` (first_run_0.13.0.json and after_fixes_0.14.4.json). Say "after the
  fixes", not "held out", for the 90: the seven misses were used to find the faults.
- When you're done, open Menu, Delete my answers in the last chat. That erases the memory and the code too.

Rehearsal: run `make ui` against the live link first; it walks the conversation and fails on any error.
