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

    d = calc.debt_check(p)
    if d["negative_surplus"]:
        rv(f"Your spending, EMIs and saving add up to about {words_inr(-d['surplus'])} a month more than your "
           "take-home pay. It's worth sorting that out first.", ["DEBT", "R-NEGATIVE-SURPLUS"])
    if p.emis:
        share = round(100 * d["ratio"])
        if d["level"] in ("heavy", "stress"):
            rv(f"EMIs take about {share}% of your take-home pay, which is {'a strain' if d['level'] == 'stress' else 'heavy'}."
               " Clearing costly loans usually comes before investing more.", ["DEBT", "R-FOIR-LEVELS", "R-DEBT-ORDER"])
        elif d["level"] == "watch":
            rv(f"EMIs take about {share}% of your take-home pay, which is worth watching.", ["DEBT", "R-FOIR-LEVELS"])
        else:
            k(f"EMIs take about {share}% of your take-home pay, which is comfortable.", ["DEBT", "R-FOIR-LEVELS"])

    i = calc.idle_cash(p)
    if p.liquid_cash is not None:
        if i["short"] > 0:
            rv(f"For your situation, an emergency fund of {i['months']} months is about "
               f"{words_inr(i['emergency_target'])}; you are about {words_inr(i['short'])} short.",
               ["IDLE", "R-EMERGENCY-MONTHS"])
        elif i["idle"] > 0:
            rv(f"About {words_inr(i['idle'])} may be sitting idle beyond your {i['months']}-month emergency fund of "
               f"{words_inr(i['emergency_target'])}. Worth discussing with {host}.", ["IDLE", "R-IDLE-CASH"])
        else:
            k(f"Your emergency fund covers about {i['months']} months, which suits your situation.",
              ["IDLE", "R-EMERGENCY-MONTHS"])

    c = calc.cover_check(p)
    t = c["term"]
    if c["term_gap"] > 0:
        rv(f"Term cover may be about {words_inr(c['term_gap'])} short of what your family would need "
           f"(about {words_inr(c['term_need'])} by the needs method).", ["COVER", "R-TERM-NEEDS"])
    elif t["need"] > 0:
        k("Your term cover meets the needs estimate.", ["COVER", "R-TERM-NEEDS"])
    else:
        k("With no one depending on your income and no loans left uncovered, term cover isn't urgent.",
          ["COVER", "R-TERM-NEEDS"])
    for flag in c["health_flags"]:
        rv(f"Health cover: {flag}.", ["COVER", "R-HEALTH-SIZE"])
    if not c["health_flags"]:
        k("Your health cover meets the suggestion for your city and family.", ["COVER", "R-HEALTH-SIZE"])

    if calc.already_free(p):
        k("Your savings may already cover life to 90, even at low returns. The focus now is protecting them.",
          ["SAVINGS_ALONE", "R-ALREADY-FREE"])
    else:
        g = calc.gap_to_goal(p)
        if g["gap"] > 0:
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
