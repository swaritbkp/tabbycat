# Hello60 phone screens: plan, research and review

Dec 27, 2026. T-10. The attendee's side of Hello60: scan the QR at the talk, answer five questions, meet "Sixty" (yourself at 60), ask a question, run the money check, book a call.

## Who and what

- **Who:** salaried people of 23 to 55 in a seminar room or a webinar, on a mid-range Android phone, venue Wi-Fi or 4G, one hand, sometimes while the host is still speaking.
- **The job:** see something true about their own money in 90 seconds, then decide whether a conversation with the host is worth it.
- **What would make them leave:** a sign-up wall, a long form, jargon, a sales push, a page that breaks on bad Wi-Fi, numbers that feel invented.

## What we take from other apps, and why

| App | What it does well | What Hello60 takes |
|---|---|---|
| Duolingo | Lets people try a lesson before signing up; moving sign-up back a few steps lifted daily users by about 20% ([Taplytics](https://taplytics.com/blog/duolingo-ab-test-onboarding)) | No sign-up at all. Name and email are asked only when the person chooses to book or get their numbers by email |
| Groww | Small first step, plain words for why each detail is needed, progress always visible ([teardown](https://productgrowth.in/insights/fintech/groww-vs-zerodha-onboarding/)) | A one-line "why we ask" under each question; a progress row during the five questions; a time promise on the first screen |
| Navi | Says how many steps there are before you start ([Setu](https://setu.co/blog/top-6-fintech-onboarding-journeys)) | "Five questions, about 90 seconds" on the welcome screen |
| Jupiter | Screens that recover from weak networks and failed saves (same source) | Answers are kept on the phone; a failed call shows a retry in place and loses nothing. Venue Wi-Fi is the normal case |
| Wealthfront | A live on-track estimate that moves as you change an input; "why this" on demand ([Appcues](https://goodux.appcues.com/blog/wealthfront-personalized-ux-copy)) | The "raise my saving 10% a year" switch redraws the life strip at once; "How is this worked out?" opens the method behind each number |
| Vanguard (NN/g) | Summary first, detail on tap; help before a step that matters ([NN/g](https://www.nngroup.com/articles/vanguard-mobile-app/)) | One result screen with two numbers; ranges and methods behind a tap; the consent text sits above the Book button, not behind a link |
| CRED | Restraint: reward before the ask, no countdowns or fake scarcity, easy to dismiss ([DEV](https://dev.to/digia_studio/creds-in-app-nudge-strategy-how-restraint-drives-engagement-362k)) | People see their own Sixty before any ask; booking is offered, never pushed; no timers, badges or "only 2 slots left" |
| Typeform | One question per screen, Enter moves on | One question per screen with the keyboard already open; Enter or Next moves on; Back works with the phone's back gesture |
| Calendly, Baymard | Clear day then time, all options visible, quick finish ([Baymard](https://baymard.com/mcommerce-usability/benchmark/mobile-page-types/time-booking-interface)) | Day strip, then times for that day; times in IST; three fields to book; a calendar file at the end |

**What we leave out:** emoji and Gen Z slang (the room includes 45 to 55 year olds), dark luxury styling, streaks and badges (Swarit's field note: people change only for real value, not gimmicks), red warnings for a gap (a gap is a planning fact, not a failure).

## Design tokens

**Idea.** Hello60 means saying hello to yourself at 60. The page borrows one thing from that idea: the pale blue of India Post's inland letter card, the letter many Indian families wrote to each other. Colour only; no stamps, postmarks or paper textures.

| Name | Hex | Use |
|---|---|---|
| Inland | #D9E8F0 | Page background |
| Letter | #F7FBFD | Surfaces: inputs, sheets, answer blocks |
| Ink | #16275B | Text, primary button, the life strip |
| Ink soft | #4B5D84 | Secondary text (5.2:1 on Inland, 6.3:1 on Letter) |
| Marigold | #E8A020 | The freedom band and focus ring; never text |
| Leaf | #2D7553 | "Looks fine" in the money check |
| Rule | #B7CDD9 | Hairlines and input borders |

**Type.** One family: Anek Latin, a variable typeface from Ek Type, a Mumbai foundry, with a width axis. Self-hosted and subset to 91 KB (the ₹ sign is a separate 2 KB file).
- Body 17/26, width 100, weight 420.
- Labels 14/20, width 92, weight 520, sentence case.
- Headings 27/32, width 108, weight 640.
- Numbers on the result screen 44/46, width 125, weight 720, tabular figures. The wide, heavy rupee figures are the one bold typographic move.

**Layout.** One column, left aligned, 20 px side margins, 440 px maximum. The main action sits in a bar at the bottom, in the thumb's reach, above the phone's safe area; it steps aside when the keyboard is open.

```
Welcome            Question (1 of 5)       Read-back              Sixty
+--------------+   +--------------+        +--------------+       +----------------------+
| Neha's talk  |   | <-   o o o o o|       | Here's what  |       | Your Sixty            |
|              |   |              |        | I heard      |       | |||||||[####]|||||... |
| Say hello    |   | What do you  |        | Spend  ₹45,000 edit |  | 26   60  63..75    90 |
| to Sixty.    |   | spend in a   |        | Save   ₹30,000 edit |  | At 60 you'd have      |
|              |   | month?       |        | Saved  ₹3,00,000    |  | ₹70 lakh–₹1.5 crore   |
| 5 questions, |   | [ 45k      ] |        | Stop   45     edit  |  | Work becomes optional |
| about 90 sec |   | ₹45,000 a month       |              |       | 61 to after 75        |
|              |   | [month|year] |        |              |       | [ ] Raise saving 10%  |
| [Start]      |   | why we ask   |        | [That's right]|      | Ask / Money check     |
+--------------+   +--[Next]------+        +--------------+       +--[Book a call]-------+
```

**The memorable element: the life strip.** One tick for every year from today's age to 90. A dot marks today, a taller tick marks 60, and a marigold band covers the freedom-age range. It draws once, left to right, when the result first appears (0.9 s; none if the phone asks for reduced motion). The step-up switch slides the band to its new place. Screen readers get the same facts as a sentence.

**Principles.**
1. Value before any ask. The first request for a name comes after the person has seen their own numbers.
2. One thing per screen until the result; then one scrolling page with the result on top.
3. Every number says where it came from: a tap shows the method and the assumptions.
4. Nothing breaks on bad Wi-Fi. Answers live on the phone until the server confirms.
5. Calm copy. A gap is shown as an amount and an age, never in red or with alarm words.

## Screens

1. **Welcome.** Host's name, "Say hello to Sixty.", what happens and how long, the first disclaimer line, Start. "Try a sample person" for judges and mentors.
2. **Five questions.** Age; spend a month; saving a month; saved so far; age you'd like to stop working. Money answers take "45k", "1.5 lakh", "dedh lakh"; a month or year switch; a live line under the field shows how the amount was read. Then one optional tap on how much of their savings is in shares or equity funds, with "Not sure" and Skip.
3. **Read-back.** Each answer as the server read it. An unclear amount ("1.5") asks "₹1,500 or ₹1,50,000?" as two buttons. "That's right" moves on.
4. **Sixty.** The life strip, the amount at 60 (range, today's rupees), the freedom-age range, the step-up switch, "How is this worked out?", the caveat. Below: Ask a question, Money check, Talk to the host. Bottom bar: Book a free call.
5. **Ask.** Eight topic chips and a text box. The answer comes in three parts: in general, for you (with your numbers), and what to ask the host. Up to 10 questions.
6. **Prepare the call.** Up to three short open questions from the coach, one at a time, each skippable.
7. **Money check.** Three short steps (cash and EMIs; cover; family and income), every field optional. Results in three lists under the host profile's labels: looks fine, worth discussing, ask in your meeting.
8. **Book.** Day strip, times, call or video or in person, name, email, consent text with a tick box, Book. Then a confirmation with the slot, "Add to calendar" and what happens next. Or "Just email me my numbers".

## Quality floor

- 159 KB on first load before compression (T-10 limit: 300 KB): HTML, CSS and JS 68 KB (about 20 KB compressed), fonts 91 KB.
- Works without the font (system fallback, sized to avoid a jump) and without view transitions.
- Touch targets at least 48 px; visible focus ring; labels on every field; live regions for read-backs and errors; reduced motion honoured; contrast 4.5:1 or better for all text.
- Phone back gesture moves one screen back; a refresh resumes where the person was.

## Review: first draft against the brief

| Score | Issue in the first draft | Change |
|---|---|---|
| 8.0 | The hub after the result was three identical rounded cards with shadows (a stock look) | Plain rows with a hairline, each saying what it does and how long it takes |
| | Gaps shown in red | Gaps in ink with the amount; red only for errors |
| | The equity question was required | Optional, with "Not sure" and Skip; the server uses 100 minus age |
| | The live read-back was computed only in the browser, so it could disagree with the server | The browser line is a hint for clear inputs only; the server's read-back is final and shown before the result |
| | The bottom bar covered inputs when the keyboard opened | The bar hides while a text field has focus |
| | The inland-letter idea drifted into stamps and textures | Colour only |
| | The life strip had no text version | A sentence for screen readers with the same facts |
| 10 | All of the above fixed; research mapped to features; budget, accessibility and failure cases set | Build |

## UI review after the first build (Dec 27): 7.5 before, 10 after

A strict pass over the built screens in a phone-sized browser (390 × 844), as a senior product designer would judge them.

| What dragged it down | Fix |
|---|---|
| Money answers opened a letter keyboard and "30" needed a second guess | Number pad, with thousand, lakh and crore buttons under the field; an unclear amount is settled by one tap |
| The money check was one long page of 13 fields | Three short steps (cash and EMIs, cover, family) with progress, back between steps, and answers kept |
| Eight topic chips made a wall on the Ask screen, and asked topics stayed | Four common questions and "4 more"; asked topics drop off; earlier answers fold away |
| "Work could become optional at 63 to after 75" read badly; the strip said "63+" | "Work becomes optional at 63 to 75+", with one plain line on what each end means and the goal |
| The strip did not show the person's own goal | A dashed mark for the goal age; "75+" shown as a faint band past 75 instead of an empty strip |
| Welcome used decorative numerals (5, 0, 1) | A small picture of the life strip and one plain line: about 90 seconds, no sign-up, every number explained |
| The read-back repeated "Did you mean…" above its own buttons | "You save: which did you mean?" and the two amounts as buttons |
| Booking did not say who you would talk to | The host's initials, name and registration line above the times |
| An answer block took the booking card's style (shared class name) and hidden topics still showed | Class names separated; hidden elements stay hidden |
| No signal when the venue Wi-Fi drops; little feedback on taps | An offline notice that says answers are safe; a short vibration on confirm, booking and results (Android); pressed states on rows |

Still to check: a physical Android phone and an iPhone on 4G before the demo (T-16).

## Conversation redesign (Dec 27): the agent is the interface

Swarit, on seeing the form screens: "The input has to be a conversation. The output also has to act like an agent and talk back... That was our moat." The backend agent (read-back, discovery coach, own-question answers) was intact; the screens hid it behind form pages and buttons. The phone side is now one conversation.

**Shape.** One chat, newest at the bottom. Hello60's messages on the left in Letter white; the person's on the right in Ink. A composer at the bottom takes free typing; quick replies above it offer the likely answers (ages, lakh and crore, month or year, the equity choices, Skip). Results arrive as cards inside the chat: the read-back, Sixty with the life strip, the money check lists, the booking slots and the confirmation.

**The conversation.**
1. Hello60 greets, names the host, says it's five quick things and no sign-up, and that it's AI with the host checking every answer.
2. Five answers, typed as people speak ("about 45k a month", "I'm 29", "dedh lakh"). Hello60 replies to each in a few words with the amount it heard. An unclear amount gets one question with two taps. A question typed mid-way ("what's a good SIP?") is kept and answered after the result, and Hello60 says so.
3. A read-back card: "Here's what I heard", with That's right and Change something.
4. The Sixty card. Hello60 then talks back about it in plain words: the range, the goal, and the gap if there is one.
5. The discovery coach takes over: up to three open questions, each with Hello60's reflection on what it heard, all skippable.
6. Own questions any time: common questions as quick replies, or free typing. Answers come in Hello60's voice: in general, for you, and what to ask the host.
7. Money check as a short run of questions (cash, EMIs, take-home pay, income type, term cover, health cover, dependants, household), each skippable, ending in the three lists.
8. Booking inside the chat: a slot card, then name and email in the composer, then a consent card and Book. A confirmation card with the calendar file.

**What stays the same.** Every number still comes from the calculators through the API; the client adds no numbers of its own beyond reading back what was typed. Every topic answer still passes the server's guard and the host's licence words. No sign-up.

**Plan review.**

| Score | Risk in the first chat plan | Change |
|---|---|---|
| 8.5 | Chat can be slower than a form for numbers | Quick replies for every likely answer; the composer stays focused; one tap settles units |
| | Free text is ambiguous | A local reading for the reply line, then the server's read-back card before any result |
| | A long money check in chat drags | Eight short questions, each with Skip and "That's enough", result at any point |
| | Chat screens look like every messenger | The inland-blue palette, the Anek type and the life strip card stay; no avatars of people, no stickers |
| | The keyboard covers new messages | The composer sits on the visual viewport and the log scrolls to the newest message |
| | Screen readers miss new messages | The log is a polite live region; cards carry text equivalents |
| | A refresh loses the chat | The transcript and step are kept on the phone and redrawn |
| 10 | All of the above | Build |
