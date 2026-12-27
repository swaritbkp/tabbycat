"""Money check (distributor, RM) or Second look (SEBI adviser): cash, debt, cover and goal.

A needs check on the person's own cash, debt, cover and goal, not a review of their funds or policies.
Sorted into keep / review / ask with the labels of the active host profile. Never says switch, sell or buy.
"""
from __future__ import annotations

from . import calc, settings
from .money import words_inr
from .schemas import LookItem


def build(p: calc.Person) -> list[LookItem]:
    host = settings.active_profile()["host_noun"]
    keep, review, ask = [], [], []

    def k(text, cites):
        keep.append(LookItem(list="keep", text=text, cites=cites))

    def rv(text, cites):
        review.append(LookItem(list="review", text=text, cites=cites))

    def dk(text, cites=("R-ADVISER-ONLY",)):       # what we don't know yet: said plainly, never guessed
        ask.append(LookItem(list="ask", text=text, cites=list(cites)))

    d = calc.debt_check(p)
    if d["no_income"]:
        dk(f"You said your take-home pay is zero right now, so I haven't sized EMIs or saving against pay. "
           f"{host.capitalize()} can go through how to manage this stretch with you.", ["DEBT", "R-ADVISER-ONLY"])
    elif d["negative_surplus"]:
        rv(f"Your spending and saving add up to about {words_inr(-d['surplus'])} a month more than your "
           "take-home pay. It's worth sorting that out first.", ["DEBT", "R-NEGATIVE-SURPLUS"])
    if d["ratio"] is not None and p.emis:
        share = round(100 * d["ratio"])
        if d["level"] in ("heavy", "stress"):
            rv(f"EMIs take about {share}% of your take-home pay, which is {'a strain' if d['level'] == 'stress' else 'heavy'}."
               " Clearing costly loans usually comes before investing more.", ["DEBT", "R-FOIR-LEVELS", "R-DEBT-ORDER"])
        elif d["level"] == "watch":
            rv(f"EMIs take about {share}% of your take-home pay, which is worth watching.", ["DEBT", "R-FOIR-LEVELS"])
        else:
            k(f"EMIs take about {share}% of your take-home pay, which is comfortable.", ["DEBT", "R-FOIR-LEVELS"])
    elif p.emis and p.monthly_income is None:
        dk("I don't know your take-home pay yet, so I haven't sized your EMIs against it.")

    i = calc.idle_cash(p)
    if p.liquid_cash is None:
        dk(f"I don't know how much cash you keep yet, so I haven't checked your emergency fund. For your situation "
           f"it would be about {i['months']} months of spending.", ["IDLE", "R-EMERGENCY-MONTHS"])
    elif i["short"] > 0:
        rv(f"For your situation, an emergency fund of {i['months']} months is about {calc.target_text(i)}; you are "
           f"about {words_inr(i['short'])} short.", ["IDLE", "R-EMERGENCY-MONTHS"])
    elif i["idle"] > 0:
        rv(f"About {words_inr(i['idle'])} may be sitting idle beyond an emergency fund of {calc.target_text(i)} "
           f"({i['months']} months). Worth discussing with {host}.", ["IDLE", "R-IDLE-CASH"])
    else:
        k(f"Your emergency fund covers the {i['months']} months that suit your situation.",
          ["IDLE", "R-EMERGENCY-MONTHS"])

    c = calc.cover_check(p)
    t = c["term"]
    if not t["known"]:
        dk(f"I don't know yet whether anyone depends on your income, so I haven't estimated term cover. "
           f"{host.capitalize()} will ask.", ["COVER", "R-TERM-NEEDS"])
    elif t["need"] == 0:
        k("With no one depending on your income and no loans left uncovered, term cover isn't urgent.",
          ["COVER", "R-TERM-NEEDS"])
    elif t["gap"] is None:
        dk(f"By the needs method your family would need about {words_inr(t['need'])} of term cover. I don't know "
           "your current cover, so I can't say if there's a gap.", ["COVER", "R-TERM-NEEDS"])
    elif t["gap"] > 0:
        rv(f"Term cover may be about {words_inr(t['gap'])} short of what your family would need "
           f"(about {words_inr(t['need'])} by the needs method).", ["COVER", "R-TERM-NEEDS"])
    else:
        k("Your term cover meets the needs estimate.", ["COVER", "R-TERM-NEEDS"])
    h = c["health"]
    if not h["known"]:
        missing = " and ".join(x for x, gone in (("your city", not h.get("city_known")),
                                                ("who is in your family", h["family"] is None)) if gone)
        dk(f"I don't know {missing} yet, so I haven't suggested a health cover amount.", ["COVER", "R-HEALTH-SIZE"])
    elif not h["covers_known"]:
        dk(f"For your city and family, about {words_inr(h['suggested'])} of health cover is suggested. I don't know "
           "your current cover, so I can't say if there's a gap.", ["COVER", "R-HEALTH-SIZE"])
    else:
        for flag in c["health_flags"]:
            rv(f"Health cover: {flag}.", ["COVER", "R-HEALTH-SIZE"])
        if not c["health_flags"]:
            k("Your health cover meets the suggestion for your city and family.", ["COVER", "R-HEALTH-SIZE"])

    if calc.already_free(p):
        k("Your savings may already cover life to 90, even at low returns. The focus now is protecting them.",
          ["SAVINGS_ALONE", "R-ALREADY-FREE"])
    else:
        g = calc.gap_to_goal(p)
        if calc.needs_hand_off(p):
            ask.append(LookItem(list="ask", cites=["GAP", "R-ADVISER-ONLY"],
                                text=f"Reaching age {p.stop_age} needs more than saving can do on its own. That's worth a "
                                     f"calm conversation with {host}, who can go through every option with you."))
        elif g["gap"] > 0:
            rv(f"At this pace there may be a gap of about {words_inr(g['gap_today'])} in today's rupees at age "
               f"{p.stop_age}; about {words_inr(g['extra_monthly'])} more a month would close it.",
               ["GAP", "R-GAP-METHOD"])
        else:
            k(f"You look on track for age {p.stop_age}.", ["GAP"])

    if p.nri_returned:
        ask.append(LookItem(list="ask", cites=["R-NRI-RETURN"],
                            text="Since you've moved back from abroad, bring up your residency status and any "
                                 "accounts or investments outside India in your meeting."))
    ask.append(LookItem(list="ask", cites=["R-ADVISER-ONLY"],
                        text=f"What fits you, and whether to change anything you hold, is a conversation with {host}. "
                             "Changing an existing plan can have costs, so don't stop anything on your own."))
    return keep + review + ask
