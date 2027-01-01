"""Everything the agent says in its own words. No digits here, ever (tests/test_agent.py checks).

Every number in a reply is a typed value filled in by render.fill, and each value names where it came from: a
tool (a calculator), the person, a product constant or an example. So "where did this ₹18.6 lakh come from?" is
answered by the transcript, and a model can never slip a number into the agent's own words.
Keys ending in ".hi" are the Hinglish version, used once the person writes in Hinglish.
"""
# What memory holds, said the same way wherever someone offers a fact Hello60 doesn't keep.
# Everything Omega Memory can hold, named in one place (Pankaj 4): the offer, the saved line and KEEPS all use it.
KEPT = ("your number of children and youngest child's age, your city, your goals, your saving promise, your risk "
        "profile, the kinds of investments you hold (types only, no amounts or account numbers), and the topics you "
        "ask about")
KEEPS = ("Memory holds only your six answers and, if they come up, " + KEPT + ", and only after you tap Remember me.")

COPY: dict[str, str] = {
    # start
    "greet": "Hi, I'm Hello60, here for {host}'s talk. I'll ask you five quick things and show you Sixty: you, "
             "at {sixty}. No sign-up.",
    "intake.intro": "Great. Type your answers the way you'd say them. I'll read them back before working anything out.",
    "intake.noted": "Great, I've noted {facts}. I'll read everything back before working anything out.",
    "pending.first": "I'll answer your question right after I show you your Sixty.",
    # the five answers
    "q.age": "How old are you?",
    "q.spend": "Roughly what does your home spend in a month? Rent, EMIs, bills, food, fees, everything.",
    "q.save": "And how much do you save or invest in a month? SIPs, EPF, PPF and RDs all count.",
    "q.saved": "How much have you saved so far, in all? FDs, funds, shares, EPF, PPF. Leave out the home you live in.",
    "q.stop": "At what age would you like work to become optional?",
    "q.equity": "Last one, and optional: how much of your savings is in shares or equity funds?",
    "ack.age.a": "{age}, noted.",
    "ack.age.b": "Thanks. {age} it is.",
    "ack.age.c": "Got it, {age}.",
    "ack.stop": "{stop}. That's {years} years from now.",
    "hint.age": "Just your age in years, like {eg}.",
    "hint.stop": "An age, like {eg}.",
    "range.age": "Hello60 works for ages {lo} to {hi}.",
    "range.stop": "Pick an age between {lo} and {hi}, please.",
    "skip.saved": "A rough total is fine, and zero is fine if there's nothing yet. It only sets the range.",
    "skip.money": "A rough guess is fine, like {eg}. It only sets the range, and you can change it later.",
    "loss": "I'm so sorry for your loss. Take this at whatever pace feels right, and skip anything you'd rather not "
            "answer today.",
    "income.spend": "That sounds like your income, thanks. For this I need what your home spends in a month, all "
                    "in. What's that, roughly?",
    "income.save": "That sounds like your income, thanks. How much of it do you save or invest each month?",
    "income.saved": "That sounds like your income, thanks. For this I need what you've saved and invested so far, "
                    "all of it together. Roughly how much?",
    "income.changed": "Thanks, that's your pay, and I don't use pay for your numbers. If your saving changed with it, "
                      "how much do you save a month now?",
    "income.age": "That sounds like your pay, thanks. I'll ask about money next. First, how old are you?",
    "hint.money": "I didn't catch an amount. Try {a}, {b} or dedh lakh.",
    "hint.total": "I see more than one amount there, and I don't want to pick the wrong one. What's the one total?",
    "unit.ask": "Is that {a} or {b}?",
    "unit.type": "Is that {a} or {b}? Type it with k or lakh, please.",
    "ack.zero.saved": "Starting from zero is fine. Everyone starts somewhere.",
    "ack.zero": "Zero, noted.",
    "ack.range": "I'll take the middle: {amount}{per}.",
    "ack.sum": "Adding those up: {parts} = {amount}{per}.",
    "ack.money.a": "{amount}{per}, got it.",
    "ack.money.b": "So {amount}{per}.",
    "ack.money.c": "Noted: {amount}{per}.",
    "equity.set": "Thanks, that sets the range of returns.",
    "equity.unsure": "No problem. I'll use a mix that suits your age.",
    "hint.equity": "Tap one of the options, or say not sure.",
    "pending.later": "Good question. I'll answer it right after I show you your Sixty. {hint}",
    # read-back and Sixty
    "readback.ask": "Here's what I heard. Is this right?",
    "readback.later": "I'll answer that right after your Sixty. Is the summary above right?",
    "readback.hint": "Tap That's right, or Change something.",
    # memory (Omega Memory): only the six answers, only on a yes, forgotten on request
    "memory.offer": "One more thing: I can remember your six answers for next time, so you won't need to type them "
                    "again. If they come up, I'd also keep " + KEPT + ". I keep nothing unless you tap Remember me, "
                    "and never your name, email or phone.",
    "memory.saved": "Done. I'll remember your six answers and, if they come up, " + KEPT + ". Nothing else.",
    "memory.updated": "I've updated what I remember.",
    "memory.code.ask": "Type your return code. It's four groups of five letters.",
    "memory.code.elsewhere": "That looks like a return code. To use it, open a new chat (Start over in the menu) and "
                             "type it there. I haven't used it in this chat.",
    "memory.code.bad": "That code didn't match, or it has run out. Check it and try again, or start fresh.",
    "memory.code.locked": "Too many tries with codes from this chat. Please wait a while, or start fresh.",
    "memory.found": "Welcome back. Here's what you asked me to remember. Is it still right?",
    "memory.found.part": "Welcome back. I have some of your answers, and need the rest first.",
    "memory.forgot": "Done. I've forgotten {what} from memory and checked, and taken {them} out of this chat's record. "
                     "I'll ask for {them} again next time. This chat still uses {them} until you close it; Delete my "
                     "answers in the menu clears the chat too.",
    "memory.forgot.none": "I have nothing to forget in this chat. If you have a return code, start a new chat with "
                          "it, then ask me.",
    "memory.forgot.all": "Done. I've forgotten everything I kept about you, and your return code no longer works.",
    "memory.device.ask_forget": "I can do that. First, someone saved their answers on this phone. Is that you? Tap Yes "
                                "and I'll ask before forgetting anything.",
    "memory.device.ask_again": "Before anything else: someone saved their answers on this phone. Is that you? I'll show "
                               "nothing until you say yes.",
    "memory.device.ask_plan": "I can show it once I know it's you. Someone saved their answers on this phone. Is that "
                              "you? I'll show nothing until you say yes.",
    "memory.plan.code": "I can show your saved plan once I know it's you. Type your return code, the four groups of "
                        "five letters, or tap Start fresh.",
    "memory.plan.none": "I'm not keeping a plan from an earlier chat here. If you saved your answers, start a new chat "
                        "and type your return code at the start.",
    "memory.plan.off": "I don't keep plans between chats here, so let's work it out again. It takes five quick "
                       "questions.",
    "memory.device.ask": "Welcome back. Someone saved their answers on this phone before. Is that you? I'll show "
                         "nothing until you say yes.",
    "memory.device.no": "Okay, starting fresh, and this phone won't ask again. A return code still works on any phone.",
    "memory.device.forgot": "Done. This phone won't ask for you again. Your answers stay, and your return code still "
                            "works.",
    "memory.same_person": "That's quite far from what I kept: {kept} by now, and you said {new}. Are you the same "
                          "person who saved these answers? I won't change anything until you say.",
    "memory.same.no": "Okay. I haven't changed anything that person kept, and this chat has let go of their answers. "
                      "Tap Let's start to begin with yours.",
    "memory.forget.queued": "I couldn't reach my memory just now, so it isn't forgotten yet. I've queued the forget and "
                            "will finish it as soon as memory is back. I won't say it's gone until it is.",
    "memory.forget.done_later": "The forget you asked for is done now: I've erased {what} from memory and checked.",
    "memory.forget.done_later.all": "The forget you asked for is done now: I've erased everything I kept about you "
                                    "and checked. Your return code no longer works.",
    "memory.down": "I can't remember things right now, so this chat carries on without that.",
    "memory.forget.kept": "Okay, I'll keep it.",
    "memory.forgot.nothing": "I'm not keeping {what}, so there's nothing to forget.",
    "memory.forgot.all.chat": "Done. I've forgotten everything I kept about you, your return code no longer works, and "
                              "this chat's answers are cleared too. Tap Let's start to begin again.",
    "memory.forgot.all.host": "Done. I've forgotten everything I kept about you, and your return code no longer works. "
                              "What you shared for your meeting with {first} stays with {first}. To delete that too, "
                              "choose Delete my answers in the menu.",
    "hint.item": "Is that one part of your spending? Tell me what your home spends in all, like this: I spend about "
                 "{eg} a month now.",
    "memory.code.keep": "Keep the code private, like a PIN. Type it, or open your return link, at the start of a new "
                        "chat. It works on any phone.",
    "memory.phone.ask": "Is this your own phone? If it is, I can remember you on it too, so next time it just asks if "
                        "it's you. On a shared phone, say no: the code is enough.",
    "memory.phone.yes": "Done. Next time on this phone I'll ask if it's you before showing anything.",
    "memory.phone.no": "Okay, this phone won't remember you. Use your code next time.",
    "memory.recall.none": "I'm not remembering anything for this chat. If you have a return code, start a new chat "
                          "with it.",
    "memory.recall.empty": "I don't have any of your answers now. You asked me to forget them.",
    "memory.already": "I'm already remembering your six answers, and your return code still works.",
    "memory.later": "I can remember your six answers once you've seen your Sixty, you at {sixty}.",
    # facts said in passing (life.py): each one kept, asked about, or declined in words
    "life.family": "Noted: {count} {kids}. I'll use it for your cover and goal numbers.",
    "life.family.age": "Noted: {count} {kids}, the youngest aged {young}. I'll use it for your cover and goal numbers.",
    "life.family.grown": "Do they still depend on your income? If they're independent, I won't plan cover or goals "
                         "for them.",
    "life.family.expecting": "Congratulations! Noted: a baby on the way, so {count} {kids} in all. I'll use it for "
                             "your cover and goal numbers.",
    "goal.range": "You said {a} to {b} years, so I've planned for {a}, the sooner one, to be safe.",
    "goal.updated": "Updated: {goal} is now {amount} in today's money.",
    "life.family.none": "Noted: no children depend on you. I'll use that for your cover numbers.",
    "life.city": "Noted: {city}, a {tier} city. It sets the health cover suggestion in your money check.",
    "life.city.unknown": "I don't have {city} in my list of Indian cities. For the health cover suggestion, tell me the "
                         "nearest big city, like this: I live in Pune.",
    "life.remembered": "I'll remember that too, since you asked me to remember you. Say forget it any time.",
    "life.not_kept.name": "Nice to meet you. I won't keep your name. " + KEEPS,
    "life.not_kept.contact": "I won't keep contact details here. {first} gets them only from the booking form. " + KEEPS,
    "life.not_kept.id": "Please don't share ID or account numbers here. I don't keep them, and nothing here needs "
                        "them. " + KEEPS,
    "life.not_kept.health": "I don't keep health details. {first} can talk through health cover with you. " + KEEPS,
    "life.not_kept.work": "Thanks. I don't keep where you work or what you do. " + KEEPS,
    "life.not_kept.belief": "I don't keep anything like that. " + KEEPS,
    "life.not_kept.taste": "Good to know, but I don't keep that. " + KEEPS,
    "life.unknown": "I don't know {thing}. You haven't told me, and I don't keep that kind of detail. " + KEEPS,
    "life.unknown.name": "I don't know your name. I never ask for it, and I don't keep it. " + KEEPS,
    "life.self": "You told me {what}: {value}.",
    "life.self.memory": "From your last visit, kept in Omega Memory: {what}, {value}.",
    "life.self.none": "I don't know {what} yet. Tell me and I'll use it.",
    "life.either": "You said two things for {what}: {a} or {b}. Which should I use?",
    "life.either.kept": "Okay, I'll keep {what} as it is.",
    "change.ask": "Which one?",
    "updated": "Updated: {what} {value}.",
    "stop.after": "Your stop age needs to be after {age}.",
    "sixty.intro": "Here's your Sixty: you, at {sixty}.",
    "sample.intro": "Here's a sample person: {name}. Their numbers are made up.",
    "talk.never": "At today's saving, work becomes optional only after {cap}, even if markets do well. "
                  "Your goal is {goal}.",
    "talk.same": "Work becomes optional at {e}, whether markets do well or poorly. Your goal is {goal}.",
    "talk.range": "If markets do well, work becomes optional at {e}; if they do poorly, {l}. Your goal is {goal}.",
    "talk.handoff": "With {years} years to go, saving more each month may not close this on its own. That's worth a "
                    "calm conversation with {first}, who can go through every option with you.",
    "talk.gap": "To make it {goal}, you'd need to save about {extra} more a month. {first} can walk you through "
                "the choices.",
    "talk.stepup": "One lever: if your saving rises {pct} a year as your pay grows, that moves to {when}. Flip the "
                   "switch on the card to see it.",
    "pending.repeat": 'You asked earlier: "{q}"',
    # coach
    "coach.offer": "Can I ask you up to three short questions, so {first} can prepare? Skip any of them.",
    "coach.offer.hi": "Kya main teen chhote sawaal poochh sakta hoon, taaki {first} taiyaar rahein? Koi bhi chhod "
                      "sakte hain.",
    "coach.done": "Thank you. {first} will read this before you talk.",
    "coach.done.hi": "Shukriya. {first} baat karne se pehle yeh padh lenge.",
    "coach.back": "Back to my question, if that's all right:",
    "coach.back.hi": "Ab meri baat par wapas aate hain:",
    # after the result
    "menu.ask": "Ask me anything about your money, or pick one below.",
    "menu.ask.hi": "Paise ke baare mein kuch bhi poochhiye, ya neeche se chuniye.",
    "topics.ask": "People often ask these:",
    "thanks": "You're welcome. Ask me anything else, or book a call with {first} whenever you're ready.",
    "thanks.hi": "Koi baat nahi. Kuch aur poochhna ho toh poochhiye, ya {first} se call book kar lijiye.",
    "share.intro": "Here's a message you can send. It has your range and goal, nothing else. You choose who sees it.",
    "share.text": "I tried Hello60 at {first}'s money talk. If I keep saving as I do now, at {sixty} I may have "
                  "about {low} to {high} in today's money. I'd like the choice to stop work at {goal}. Can we look "
                  "at it together?",
    # deeper look (optional): risk profile, what you own, portfolio facts
    "deep.off": "A risk profile and a look at what you own are for your meeting with {first}, who can go through "
                "them properly with you.",
    "deep.offer": "Want to go deeper? A short risk profile and a look at what you already own take about four "
                  "minutes. It's optional, and {first} gets a much fuller picture.",
    "deep.intro": "Let's do it. First, {n} quick questions on how you feel about ups and downs. There are no right "
                  "answers; tap what fits, or skip any.",
    "risk.hint": "Tap the option that fits best, or Skip.",
    "risk.few": "I need at least a few of those answers to work out a profile. We can come back to it any time.",
    "risk.result": "Your risk profile: {name}. {means}",
    "risk.set_by.capacity": "Your plan can take a little less risk than you'd be willing to, so it sets the profile.",
    "risk.set_by.willingness": "You'd rather take a little less risk than your plan could absorb, so your comfort "
                               "sets the profile.",
    "risk.set_by.both": "Your comfort and what your plan can absorb agree.",
    "risk.fit.above": "Your savings lean more towards shares than people with this profile usually hold. That's "
                      "worth a conversation with {first}.",
    "risk.fit.inside": "Your mix in shares sits where this profile usually is.",
    "risk.fit.below": "Your savings lean less towards shares than this profile usually holds. {first} can talk "
                      "through whether that suits your goal.",
    "risk.unknown": "I scored {what} in the middle because I don't know them yet; the money check fills that in.",
    "risk.unknown.skipped": "I scored {what} in the middle because those were skipped, so nothing is assumed either way.",
    "hold.way": "Now, what do you already own? You can upload your CAS statement, the one CAMS, KFintech, NSDL or "
                "CDSL emails you, or just tap what you have.",
    "hold.pick": "Tap everything you have, then Done. Leave out the home you live in.",
    "hold.none": "No problem. Nothing to look at yet, and that's a fine place to start.",
    "hold.amt": "Roughly how much is in {kind}?",
    "hold.hint": "A rough amount is fine, like {eg}, or tap Skip.",
    "cas.intro": "Upload the PDF and type its password. I read it once, keep only fund names, categories and values, "
                 "and throw away the file, the password, your PAN and contact details straight away.",
    "cas.fail": "{why}",
    "cas.read": "Read your {issuer} statement dated {as_of}: {n} holdings.",
    "port.intro": "Here's what you own, in one place.",
    "port.note": "These are facts about what you hold, not a view on what to change. {first} can talk them through "
                 "with you.",
    "deep.use.ask": "Your statement shows {total} in investments, and you told me {saved} saved so far. Shall I use "
                    "the statement's figure for your Sixty?",
    "deep.used": "Done. Here's your Sixty with the figures from your statement.",
    "deep.kept": "Sure, I'll keep your own figures.",
    # goal planner, promise to future me, letter from you at sixty
    "goal.ask": "Which goal shall we plan for?",
    "goal.amt": "What would {goal} cost if you paid for it today? A rough figure is fine.",
    "goal.amt.hint": "I didn't catch an amount. Try {eg}.",
    "goal.years": "And in how many years will you need it?",
    "goal.years.hint": "A number of years, like {eg}.",
    "goal.result": "{goal} may cost {then} by then, up from {today} today, because these costs rise about {rate} a year.",
    "goal.monthly": "Saving about {low} to {high} a month gets you there. The lower figure is if returns go well.",
    "goal.share": "That's roughly {pct} of what you save each month now.",
    "goal.share.over": "That's more than you save each month now, so it's worth weighing against your other goals "
                       "with {first}.",
    "goal.nosaving": "You aren't saving monthly yet, so this is a good first goal to start with.",
    "goal.safe": "Because it's close, I've assumed fixed income only. Shares can fall just when you need the money.",
    "promise.ask": "Here's a small promise you can make to future you: raise your monthly saving a little at every "
                   "pay rise, when it hurts least. How much?",
    "promise.month": "When does your pay usually go up?",
    "promise.result": "Promise made. From {month}, your saving rises {pct} every year. Work could become optional "
                      "{after}, instead of {before}.",
    "promise.result.same": "Promise made. From {month}, your saving rises {pct} every year. Work could still become "
                           "optional {after}, and you'd have more at sixty.",
    "promise.result.late": "Promise made. From {month}, your saving rises {pct} every year. On its own that doesn't "
                           "make work optional {before}, but it does raise what you'd have at sixty to {low} to "
                           "{high} in today's money.",
    "promise.note": "It's your promise, not a product. Add the reminder to your calendar, and change or drop it "
                    "any time.",
    "promise.off": "Your promise is off. No harm done; you can make one again any time.",
    "whatif.read": "I read that as {levers}.",
    "whatif.not_more": "You already save {now} a month, so that wouldn't be a rise. Try a higher amount.",
    "whatif.how_often": "Is that {amount} more every month, or once? If it's monthly, type it with a month at the end. "
                        "If it's a one-time amount, {first} can work that through with you.",
    "whatif.result": "Then work could become optional {freedom}, and at sixty you'd have {sixty} in today's money.",
    "whatif.wait": "Waiting {wait} years to start that would cost about {years} of freedom.",
    "whatif.more": "Tap Try what-ifs to move the levers yourself.",
    "letter.intro": "Here's a letter from you at {sixty}, written only from your own numbers.",
    "deep.done": "That's the deeper look done. {first} will see your profile and holdings before your call.",
    # market facts
    "market.note": "These are facts about the markets, not a forecast, and they don't change your Sixty. {first} "
                   "can talk through what they mean for you.",
    "market.missing": "I couldn't check {what} just now, so I've left it out rather than guess.",
    "market.forecast": "Nobody can say where markets or rates will go next, and I won't guess. I've saved your "
                       "question for {first}, who can talk through what a rise or a fall would mean for your plan.",
    # money check
    "mc.intro": "{n} quick questions on cash, cover and family. Skip any; where I don't know something, I'll say "
                "so rather than guess.",
    "mc.label": "{i} of {n}",
    "mc.liquid_cash": "How much cash can you reach within a week? Savings account, FDs and liquid funds.",
    "mc.emis": "What do your EMIs add up to each month?",
    "mc.emi_ends": "When do those EMIs end? It changes what you'll need after you stop.",
    "mc.emi_before": "I've taken your EMIs as ending before you stop at {stop}, so they're not in your spending after "
                     "that. If they run longer, tell me and the numbers will change.",
    "mc.gap_smaller": "That changes my earlier answer: with these details the gap is smaller, and saving more each "
                      "month could now close it. Your Sixty card and the what-ifs use the new numbers.",
    "mc.emi_after": "Your EMIs are counted in your spending after you stop at {stop}, until they end.",
    "mc.monthly_income": "And your take-home pay a month, after tax?",
    "mc.income_type": "Is that a fixed salary, variable pay, or your own work?",
    "mc.term_cover": "How much term life cover do you have? Pure term only, not endowment or ULIP.",
    "mc.health_own": "Health cover you bought yourself?",
    "mc.health_employer": "And health cover from work?",
    "mc.dependants": "How many people depend on your income?",
    "mc.household": "Which fits your home?",
    "mc.city": "Which city do you live in? It sets the health cover suggestion.",
    "mc.cash_high": "{cash} in cash is more than your total savings of {saved}. If the cash is right, type "
                    "it again. If your total savings are higher, finish this first, then type actually I have saved, "
                    "with the new total.",
    "mc.hint.money": "An amount please, like {eg}, or tap Skip.",
    "mc.hint.pick": "Tap one of the options, or Skip.",
    "mc.done": "Here's your {check}. {first} sees this list before your call.",
    # booking
    "book.none": "{first} has no free times this week. I can have {first} email you instead.",
    "book.slots": "Here are {first}'s free times. {first} reads your answers before you talk, so the call starts "
                  "where you are.",
    "book.mode": "Phone, video or in person?",
    "book.contact": "Last step: your name and email, so {first} can reach you. They go only to {first}, not into "
                    "this chat.",
    "email.intro": "Fine. {first} will check your numbers and email them to you. No call needed.",
    "contact.hint": "Please use the short form above. Your name and email go only to {first}.",
    "book.taken": "That time was just taken. Here are the times still free.",
    "book.done": "Your meeting is booked. Add it to your calendar.",
    "email.done": "Done. {first} will check your numbers and email them to you.",
    "slot.hint": "Pick a time from the card above, or tap an option below.",
    "contact.bad": "That form didn't go through: {why}",
    # housekeeping
    "injection": "I can only work with your own answers here, so I've left that one alone.",
    "stale": "That button is from earlier in our chat. Here's where we are now.",
    "error": "Something went wrong on my side. Your answers are safe; please try that again.",
}

# Hints inside the text box. Not replies, so examples with digits are fine here.
PLACEHOLDER = {"age": "Your age, like 29", "stop": "Like 55", "spend": "Like 45k or 1.2 lakh", "save": "Like 15k",
               "saved": "Like 5 lakh", "text": "Type here", "question": "Ask a question",
               "coach": "A sentence or two is plenty", "code": "Your return code", "mc_money": "Type or tap", "contact": "Type here"}
