"""Walk the whole Hello60 conversation in a real phone-sized browser (optional; not part of CI).

Usage: make run (in another shell), then
  CHROMIUM=/path/to/chromium OUT=/tmp/shots python3 scripts/ui_walk.py
Needs: pip install playwright. Fails on any console error or a step that does not happen.
Accessibility: set AXE=/path/to/axe.min.js (npm pack axe-core) to also fail on any axe-core violation.
"""
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

BASE = os.getenv("HELLO60_URL", "http://localhost:8000")
OUT = os.getenv("OUT", "/tmp/shots")
CHROMIUM = os.getenv("CHROMIUM") or None
AXE = os.getenv("AXE")
AXE_JS = Path(AXE).read_text(encoding="utf-8") if AXE else ""


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox", "--headless=new", "--single-process", "--no-zygote"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                  locale="en-IN", timezone_id="Asia/Kolkata", reduced_motion="reduce")
        pg = await ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

        async def shot(name):
            await pg.wait_for_timeout(300)
            await pg.screenshot(path=f"{OUT}/{name}.png")

        async def bot_says(text, timeout=8000):
            await pg.wait_for_function("t => [...document.querySelectorAll('.msg.bot p')].some(p => p.textContent.includes(t))",
                                       arg=text, timeout=timeout)
            await pg.wait_for_function("() => !document.querySelector('.composer.busy')", timeout=timeout)

        async def type_(text):
            await pg.fill("#say", text)
            await pg.press("#say", "Enter")

        async def tap(label):
            await pg.locator(".qr", has_text=label).first.click()

        await pg.goto(BASE + "/e/talk-dec30")
        await bot_says("five quick things")
        await tap("Let's start"); await bot_says("How old are you?")
        await type_("I'm 26"); await bot_says("spend in a month")
        await type_("my CTC is 18 lakh"); await bot_says("sounds like your income")                 # income is not spend
        await type_("no idea"); await bot_says("A rough guess is fine")                             # typed skip
        await type_("about 45k a month"); await bot_says("save or invest")
        await type_("what is a good SIP amount?"); await bot_says("right after I show you")      # a question mid-way is kept
        await type_("30"); await bot_says("₹30,000 or")
        await tap("₹30,000"); await bot_says("saved so far")
        await type_("3 lakh"); await bot_says("work to become optional")
        await tap("45"); await bot_says("shares or equity")
        await tap("About half"); await bot_says("Is this right?")
        await shot("c1-readback")
        await tap("That's right"); await bot_says("Can I ask you up to three", timeout=15000)
        await pg.wait_for_selector(".card.sixty")
        await shot("c2-sixty")
        await pg.click("[data-act=stepup]")
        await tap("Sure"); await pg.wait_for_selector(".lbl")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await type_("Should I put my bonus in an FD?"); await bot_says("Back to my question", timeout=10000)  # answered, then asked again
        await type_("I want to retire early and travel"); await bot_says('You said "', timeout=10000)   # follows their words
        await tap("Skip this one"); await pg.wait_for_timeout(1500)
        if await pg.locator(".qr", has_text="Skip this one").count():
            await tap("Skip this one")
        await bot_says("Ask me anything", timeout=10000)
        await type_("Should I prepay my home loan?"); await pg.wait_for_selector(".bot.host", timeout=10000)
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await shot("c3-answers")
        await type_("actually I spend 50k"); await bot_says("Updated: you spend", timeout=10000)      # a correction
        await bot_says("Is this right?", timeout=10000); await tap("That's right")
        await bot_says("Can I ask you up to three", timeout=15000); await tap("Not now")
        await tap("Money check"); await bot_says("quick questions on cash")
        await type_("2 lakh"); await bot_says("EMIs")
        await tap("None"); await bot_says("take-home")
        await type_("90k"); await bot_says("fixed salary")
        await tap("Fixed salary"); await bot_says("term life cover")
        await tap("That's enough"); await pg.wait_for_selector(".list", timeout=10000)
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await bot_says("Want to go deeper?")                                                       # the optional deeper look
        await tap("Deeper look"); await bot_says("investments fell by a fifth")
        for opt in ("Wait it out", "Some ups and downs", "A little, through", "Growing it over", "I'd worry", "Carry on"):
            await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
            await tap(opt)
        await pg.wait_for_selector(".card.risk", timeout=10000); await pg.wait_for_selector(".stamp", timeout=10000)
        await pg.wait_for_function("() => !document.getElementById('ring').hidden"); await shot("c3a-risk")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Upload my CAS statement"); await pg.wait_for_selector("[data-act=cas]")
        await pg.set_input_files("[data-act=cas] [name=file]", str(Path(__file__).parent.parent / "tests/fixtures/not_cas.pdf"))
        await pg.check("[data-act=cas] [name=ok]"); await pg.click("[data-act=cas] button[type=submit]")
        await bot_says("couldn't read that as a CAS", timeout=15000)
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Tap what I own instead"); await pg.wait_for_selector("[data-kind=mf]")
        await pg.click("[data-kind=mf]"); await pg.click("[data-kind=fd]"); await pg.click("[data-act=done]")
        await bot_says("how much is in mutual funds"); await type_("6 lakh")
        await bot_says("how much is in fds"); await type_("2 lakh")
        await pg.wait_for_selector(".card.portfolio", timeout=10000); await bot_says("deeper look done")
        await shot("c3b-deeper")
        await pg.click("#ring"); await pg.wait_for_selector(".steps"); await shot("c3c-progress"); await pg.click("[data-close]")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Try what-ifs"); await pg.wait_for_selector(".wi-out .figure")                   # the what-if levers
        await pg.evaluate("() => { const r = document.querySelector('.wi [name=extra]'); r.value = 10000; r.dispatchEvent(new Event('input')); }")
        await pg.click("[data-seg=step_up][data-v='0.1']"); await pg.wait_for_selector(".wi-out .wait", timeout=8000)
        await shot("c3d-whatif")
        await pg.click(".wi [data-act=keep]"); await bot_says("When does your pay usually go up?")   # the promise
        await tap("Apr"); await pg.wait_for_selector(".card.promise", timeout=10000); await bot_says("not a product")
        await tap("Plan a goal"); await bot_says("Which goal")                                       # a goal
        await tap("Child's education"); await bot_says("if you paid for it today")
        await type_("25 lakh"); await bot_says("how many years")
        await tap("15"); await pg.wait_for_selector(".card.goal", timeout=10000); await shot("c3e-goal")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Letter from you at 60"); await pg.wait_for_selector(".card.letter", timeout=15000)  # the letter
        await shot("c3f-letter")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await pg.locator(".receipt").last.click(); await pg.wait_for_selector(".sheet .sheet-h")      # how I got this
        await shot("c3g-receipt"); await pg.click("[data-close]")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await type_("what if I save 10k more and stop at 55?"); await bot_says("I read that as")        # a what-if in words
        await pg.click("#menu"); await pg.click("[data-m=big]")                                       # larger text
        await pg.wait_for_function("() => document.documentElement.classList.contains('big-text')"); await shot("c3h-big")
        await pg.click("#menu"); await pg.click("[data-m=big]")
        await pg.wait_for_function("() => !document.documentElement.classList.contains('big-text')")
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Book a free call"); await pg.wait_for_selector("[data-slot]", timeout=10000)
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await pg.locator("[data-slot]").nth(1).click(); await bot_says("Phone, video or in person?")
        await tap("Video"); await bot_says("your name and email")
        await pg.fill(".contact [name=name]", "Riya Nair"); await pg.fill(".contact [name=email]", "riya@example.com")
        await pg.check(".contact [name=consent]"); await pg.click(".contact button[type=submit]")
        await pg.wait_for_selector(".card.booked", timeout=10000); await bot_says("confirmation is on its way")
        await shot("c4-booked")
        await pg.reload(); await pg.wait_for_selector(".card.booked")                               # a refresh keeps the chat
        await pg.wait_for_function("() => !document.querySelector('.composer.busy')")
        await tap("Share with family"); await bot_says("Here's a message you can send")
        await pg.wait_for_selector(".qr >> text=Send on WhatsApp")
        pg2 = await ctx.new_page(); await pg.close()                                                # closing the tab keeps it too
        pg2.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        await pg2.goto(BASE + "/e/talk-dec30"); await pg2.wait_for_selector(".card.booked")
        await pg2.wait_for_selector(".qr >> text=My booking")                                       # the server's buttons came back
        if AXE:                                     # a separate context: axe is injected, which the page's CSP would block
            actx = await b.new_context(viewport={"width": 390, "height": 844}, bypass_csp=True, reduced_motion="reduce")
            apg = await actx.new_page()
            await apg.goto(BASE + "/"); await apg.wait_for_selector(".qr")
            await apg.click("#menu"); await apg.click("[data-m=sample]"); await apg.click("[data-sample=riya]")
            await apg.wait_for_selector(".card.sixty")
            await apg.wait_for_function("() => !document.querySelector('.composer.busy')", timeout=20000)
            await apg.evaluate(AXE_JS)
            found = await apg.evaluate("async () => (await axe.run(document)).violations.map(v => v.id + ': ' + v.help)")
            errs += [f"axe: {v}" for v in found]
        await b.close()
        if errs:
            raise SystemExit("console errors:\n" + "\n".join(errs))
        print("whole conversation walked; no console errors")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    asyncio.run(main())
