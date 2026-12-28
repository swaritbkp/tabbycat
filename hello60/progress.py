"""Progress and badges, computed from the saved session (a pure function of state, so it never drifts).

The ring counts only what the person does for themselves: the five answers, Sixty, the coach questions, the money
check, the risk profile and what they own. Booking a call earns a badge but is not part of 100%, so the ring never
pushes anyone towards a sale. Confetti is reserved for good moments; a hand-off result gets the badge quietly.
"""
from __future__ import annotations

from . import calc, coach, settings
from .store import Session

FIELDS = ("age", "spend", "save", "saved", "stop")
STEPS = [  # id, label, minutes for the next-step hint
    ("answers", "Five answers", 1),
    ("sixty", "Your Sixty", 0),
    ("coach", "A few questions about you", 2),
    ("check", "Money check", 2),
    ("risk", "Risk profile", 2),
    ("holdings", "What you own", 2),
]
BADGES = [  # id, name, what it means
    ("sixty", "Sixty unlocked", "You know roughly where you'll be at 60."),
    ("honest", "Honest answers", "You told us what matters to you, not just the numbers."),
    ("safety", "Safety net checked", "You know if your emergency fund and cover hold up."),
    ("know", "Know yourself", "You know how much risk your plan can carry, and how much you're comfortable with."),
    ("xray", "Portfolio x-ray", "You've seen what you own in one place."),
    ("full", "Full picture", "Everything a planner would ask first, done."),
    ("pro", "Planned with a pro", "A real person will go through it with you."),
    ("goal", "Goal mapped", "You know what one goal costs and what it takes each month."),
    ("promise", "Promise to future me", "You'll raise your saving a little at every pay rise."),
]
QUIET_WHEN_HARD = {"sixty"}


def step_done(s: Session) -> dict[str, float]:
    answered = sum(1 for f in FIELDS if f in s.draft) if not s.answers_confirmed else 5
    turns = coach.knowledge()["coach_max_turns"]
    coach_done = coach.next_question(s)["done"] if s.answers_confirmed else False
    deep = s.deep or {}
    out = {
        "answers": answered / 5,
        "sixty": 1.0 if s.answers_confirmed else 0.0,
        "coach": 1.0 if coach_done else min(1.0, len(s.discovery) / turns),
        "check": 1.0 if s.second_look else 0.0,
        "risk": 1.0 if deep.get("risk") else 0.0,
        "holdings": 1.0 if deep.get("holdings") is not None else 0.0,
    }
    if not settings.deeper_look():                  # steps the host can't offer don't count toward 100%
        out.pop("risk"); out.pop("holdings")
    return out


def earned(s: Session) -> list[str]:
    d = step_done(s)
    out = []
    if d["sixty"] == 1:
        out.append("sixty")
    if d["coach"] == 1 and s.discovery:
        out.append("honest")
    if d["check"] == 1:
        out.append("safety")
    if d.get("risk") == 1:
        out.append("know")
    if d.get("holdings") == 1:
        out.append("xray")
    if all(v == 1 for v in d.values()):
        out.append("full")
    if s.booking:
        out.append("pro")
    plans = s.plans or {}
    if plans.get("goals"):
        out.append("goal")
    if plans.get("promise"):
        out.append("promise")
    return out


def hard_result(s: Session) -> bool:
    return s.person is not None and calc.needs_hand_off(s.person)


def snapshot(s: Session) -> dict:
    """For TurnOut.progress. new = badges earned this turn (and recorded so they show once)."""
    d = step_done(s)
    have = earned(s)
    new = [b for b in have if b not in s.badges]
    s.badges.extend(new)
    pct = round(100 * sum(d.values()) / len(d))
    nxt = next(((sid, label, mins) for sid, label, mins in STEPS if sid in d and d[sid] < 1), None)
    names = {b: (n, m) for b, n, m in BADGES}
    celebrate = [b for b in new if not (b in QUIET_WHEN_HARD and hard_result(s))]
    return {
        "pct": pct,
        "steps": [{"id": sid, "label": label, "done": round(d[sid], 2)} for sid, label, _ in STEPS if sid in d],
        "badges": [{"id": b, "name": names[b][0], "means": names[b][1]} for b in s.badges],
        "all_badges": len(BADGES),
        "new": [{"id": b, "name": names[b][0], "means": names[b][1]} for b in new],
        "confetti": bool(celebrate),
        "next": {"id": nxt[0], "label": nxt[1], "minutes": nxt[2]} if nxt and s.answers_confirmed else None,
    }
