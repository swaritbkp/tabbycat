"""Money check (distributor, RM) or Second look (SEBI adviser): idle cash, cover, gap to goal.

A needs check on the person's own cash, cover and goal, not a review of their funds or policies.
Sorted into keep / review / ask with the labels of the active host profile. Never says switch, sell or buy.
"""
from __future__ import annotations

from . import calc, settings
from .engine import second_look as run_checks
from .money import words_inr
from .schemas import LookItem


def build(p: calc.Person) -> list[LookItem]:
    host = settings.active_profile()["host_noun"]
    r = run_checks(p)
    keep, review, ask = [], [], []

    idle = r["idle"]
    if idle["idle"] > 0:
        review.append(LookItem(list="review", cites=["IDLE", "R-IDLE-CASH"],
            text=f"About {words_inr(idle['idle'])} may be sitting idle beyond your emergency fund of "
                 f"{words_inr(idle['emergency_target'])}. Worth discussing with {host}."))
    elif idle["short"] > 0:
        review.append(LookItem(list="review", cites=["IDLE", "R-EMERGENCY-6M"],
            text=f"Your emergency fund is about {words_inr(idle['short'])} short of six months of spend and EMIs."))
    else:
        keep.append(LookItem(list="keep", cites=["IDLE"], text="Your emergency fund looks about right."))

    cover = r["cover"]
    if cover["term_gap"] > 0:
        review.append(LookItem(list="review", cites=["COVER", "R-TERM-15Y"],
            text=f"Term cover may be about {words_inr(cover['term_gap'])} short of the estimate."))
    else:
        keep.append(LookItem(list="keep", cites=["COVER"], text="Your term cover meets the estimate."))
    for flag in cover["health_flags"]:
        review.append(LookItem(list="review", cites=["COVER", "R-HEALTH-FLOOR"], text=f"Health cover: {flag}."))
    if not cover["health_flags"]:
        keep.append(LookItem(list="keep", cites=["COVER"], text="Your health cover meets the rule of thumb."))

    gap = r["gap"]
    if gap["gap"] > 0:
        review.append(LookItem(list="review", cites=["GAP", "R-GAP-METHOD"],
            text=f"At this pace there may be a gap of about {words_inr(gap['gap_today'])} in today's rupees at "
                 f"age {p.stop_age}; about {words_inr(gap['extra_monthly'])} more a month would close it."))
    else:
        keep.append(LookItem(list="keep", cites=["GAP"], text=f"You look on track for age {p.stop_age}."))

    ask.append(LookItem(list="ask", cites=["R-ADVISER-ONLY"],
        text=f"What fits you, and whether to change anything you hold, is a conversation with {host}. "
             "Changing an existing plan can have costs, so don't stop anything on your own."))
    return keep + review + ask
