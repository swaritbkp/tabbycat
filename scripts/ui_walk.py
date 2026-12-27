"""Walk every phone screen in a real browser and save screenshots (optional; not part of CI).

Usage: make run (in another shell), then
  CHROMIUM=/path/to/chromium OUT=/tmp/shots python3 scripts/ui_walk.py
Needs: pip install playwright. Fails on any console error.
"""
import asyncio
import os

from playwright.async_api import async_playwright

BASE = os.getenv("HELLO60_URL", "http://localhost:8000")
OUT = os.getenv("OUT", "/tmp/shots")
CHROMIUM = os.getenv("CHROMIUM") or None
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROMIUM, args=["--no-sandbox", "--headless=new", "--single-process", "--no-zygote"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, locale="en-IN", timezone_id="Asia/Kolkata")
        pg = await ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        async def shot(name, full=False):
            await pg.wait_for_timeout(450); await pg.screenshot(path=f"{OUT}/{name}.png", full_page=full)
        await pg.goto(BASE + "/e/talk-dec30"); await shot("01-welcome")
        async def step(text):
            await pg.wait_for_function("t => document.querySelector('h1') && document.querySelector('h1').textContent.includes(t)", arg=text)
            await pg.wait_for_timeout(300)
        await pg.click("#start"); await step("How old"); await pg.fill("#ans", "26"); await shot("02-age")
        await pg.click("#next"); await step("spend"); await pg.fill("#ans", "45k"); await shot("03-spend")
        await pg.click("#next"); await step("save or invest"); await pg.fill("#ans", "30"); await shot("04-save-ambiguous")
        await pg.click("[data-unit='thousand']"); await shot("04b-save-unit"); await pg.click("#next"); await step("saved so far"); await pg.fill("#ans", "3 lakh")
        await pg.click("#next"); await step("optional"); await pg.click("[data-chip='45']"); await shot("05-stop")
        await pg.click("#next"); await step("shares"); await shot("06-equity")
        await pg.click("[data-pick='about_half']"); await pg.wait_for_selector(".rows"); await shot("07-readback")
        await pg.click("#ok"); await pg.wait_for_selector(".strip"); await pg.wait_for_timeout(1000); await shot("08-sixty"); await shot("08b-sixty-full", True)
        await pg.click("#stepup"); await pg.wait_for_timeout(600); await shot("09-stepup")
        await pg.click("#how"); await pg.wait_for_timeout(800); await shot("10-how"); await pg.click("[data-close]")
        await pg.click("[data-to='ask']"); await shot("11-ask")
        await pg.click("[data-topic='sip_enough']"); await pg.wait_for_selector(".answer"); await shot("12-answer", True)
        await pg.click("#more-topics"); await shot("12b-more-topics")
        await pg.go_back(); await pg.click("[data-to='check']"); await shot("13-check")
        await pg.fill("#liquid_cash", "2 lakh"); await pg.fill("#emis", "0"); await pg.fill("#monthly_income", "90k")
        await pg.click("#mcgo"); await step("Cover"); await pg.fill("#health_employer", "5 lakh"); await shot("13b-check-cover")
        await pg.click("#mcgo"); await step("Family"); await shot("13c-check-family")
        await pg.click("#mcgo"); await pg.wait_for_selector(".list"); await shot("14-check-result", True)
        await pg.go_back(); await pg.click("[data-to='coach']"); await pg.wait_for_selector("#ctext"); await shot("15-coach")
        await pg.go_back(); await pg.click(".bar [data-to='book']"); await pg.wait_for_selector(".day"); 
        await pg.click(".times .chip >> nth=1"); await pg.fill("#name", "Riya Nair"); await pg.fill("#email", "riya@example.com"); await pg.check("#consent"); await shot("16-book", True)
        await pg.click("#bookgo"); await pg.wait_for_selector(".when"); await shot("17-booked")
        await b.close()
        if errs:
            raise SystemExit("console errors:\n" + "\n".join(errs))
        print("all screens walked; no console errors")
if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    asyncio.run(main())
