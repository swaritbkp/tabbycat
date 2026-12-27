"""The host's brief, laid out on the six-step planning process. Deterministic template, no model.

Every number cites a calc id and every fact a rule id. Steps 1 to 3 (understand, goals, analyse) are filled
from what the person confirmed and said; steps 4 to 6 are the host's, so the brief only frames them. For a
distributor or RM host the brief is facts and questions only: no advice and no plan.
"""
from __future__ import annotations

from . import calc, coach, settings
from .money import words_inr
from .store import Session, new_id


def _age(a: int | None) -> str:
    return "after 75" if a is None else str(a)


def _area_lines(s: Session) -> list[str]:
    """One line per planning area with the person's numbers, then up to two cited points to cover."""
    head = _area_heads(s)
    points = coach.points_by_area(s)
    out = []
    for area in [a["id"] for a in coach.knowledge()["areas"]]:
        out.append(head[area])
        out += [f"  - To cover: {c['point']} [{', '.join(c['cites'])}]" for c in points.get(area, [])]
    return out


def _area_heads(s: Session) -> dict[str, str]:
    p, sig = s.person, coach.signals(s)
    g, sp = calc.gap_to_goal(p), calc.spend_at_stop(p)
    checked = bool(s.second_look)
    lines: dict[str, str] = {}
    if checked and p.liquid_cash is not None:
        i = calc.idle_cash(p)
        state = (f"short by about {words_inr(i['short'])}" if i["short"] > 0
                 else f"about {words_inr(i['idle'])} beyond it")
        lines["cash_flow"] = (f"- **Cash flow and emergency fund:** six months is about {words_inr(i['emergency_target'])}; "
                     f"they are {state}. [IDLE]")
    else:
        lines["cash_flow"] = ("- **Cash flow and emergency fund:** not checked. Ask about cash in hand and EMIs.")
    if checked:
        c = calc.cover_check(p)
        term = (f"term need about {words_inr(c['term_need'])}, gap about {words_inr(c['term_gap'])}"
                if p.dependants else "no dependants given")
        health = "; ".join(c["health_flags"]) or "health cover meets the rule of thumb"
        lines["protection"] = (f"- **Protection:** {term}; {health}. [COVER]")
    else:
        lines["protection"] = ("- **Protection:** not checked. Ask about dependants, term cover and health cover.")
    lines["goals"] = (f"- **Goals and investing:** saving {words_inr(p.monthly_saving)} a month; gap at {p.stop_age} "
                 f"about {words_inr(g['gap_today'])} in today's rupees"
                 + (f", or about {words_inr(g['extra_monthly'])} more a month." if g["gap"] > 0 else ", none.")
                 + " [GAP]")
    lines["retirement"] = (f"- **Retirement:** spending of {words_inr(sp['today'])} a month may cost about "
                 f"{words_inr(sp['future'])} a month at {p.stop_age}."
                 + (" A yearly step-up moves their freedom age noticeably." if "step_up_helps" in sig else "")
                 + " [SPEND_AT_STOP]")
    lines["tax"] = ("- **Tax:** Hello60 answers no tax questions. Ask: "
                    + coach.knowledge()["meeting_questions"]["tax"])
    lines["estate"] = ("- **Nominations and will:** "
                 + ("they have dependants; check nominees on PF, bank and investments." if "has_dependants" in sig
                    else "ask whether nominees are up to date."))
    return lines


def draft(s: Session) -> dict:
    p = s.person
    if p is None:
        raise ValueError("no confirmed answers")
    prof = settings.active_profile()
    a, b, f = calc.sixty(p), calc.sixty(p, calc.STEP_UP), calc.freedom_range(p)
    lines = [
        f"# Hello60 {prof['brief_title'].lower()}",
        "",
        "## 1. Their situation (as confirmed by them)",
        f"- Age {p.age}; would like to stop at {p.stop_age}.",
        (f"- Household spend {words_inr(p.monthly_spend)} a month (EMIs not included); saving "
         f"{words_inr(p.monthly_saving)} a month; savings so far {words_inr(p.savings_so_far)}."),
        "",
        "## 2. Their goals and concerns, in their words",
    ]
    if not s.questions:
        lines.append("- No question of their own yet.")
    for q in s.questions:
        lines.append(f'- Asked: "{q["text"]}" (answered on topic: {q["topic"]})' if q.get("topic")
                     else f'- Asked: "{q["text"]}" (for you to answer)')
    for d in s.discovery:
        said = "skipped" if d["skipped"] else f'"{d["answer"]}"'
        lines.append(f'- {d["question"]} {said}')
        lines.append(f'  - Why it was asked: {d["why"]}')
    lines += [
        "",
        "## 3. What Hello60 showed them",
        (f"- Wealth at 60, today's rupees: {words_inr(a['low'])} to {words_inr(a['high'])} as now; "
         f"{words_inr(b['low'])} to {words_inr(b['high'])} with a 10% yearly step-up. [SIXTY_A, SIXTY_B]"),
        f"- Freedom age: {_age(f['earliest'])} to {_age(f['latest'])}. [FREEDOM]",
        "",
        "### By planning area",
        *_area_lines(s),
    ]
    if s.second_look:
        lines += ["", f"### {prof['check_name']}"]
        for item in s.second_look:
            lines.append(f"- {item['list'].upper()}: {item['text']} [{', '.join(item['cites'])}]")
    lines += ["", "## 4 to 6. Your meeting"]
    if s.booking:
        lines.append(f"- Booked: {s.booking['slot_iso']} ({s.booking['mode']}).")
    lines += ["- Open with what looks fine, then the questions they asked, then one area to work on together.",
              "- Questions to start with, one at a time:"]
    lines += [f"  - {q}" for q in coach.meeting_questions(s)]
    lines.append("- Reflect back their own words before any number, and name the cost of any change.")
    if not prof.get("may_show_plan_after_approval"):
        lines += ["", "_Needs brief for a distributor or RM: facts and questions only, no advice or plan._"]
    lib = coach.library()
    lines += ["", (f"_Knowledge library v{lib['version']} ({lib['updated']}). Draft rules are marked in "
                   "rules/rules.yaml until verified._")]
    return {"brief_id": new_id("brf"), "session_id": s.session_id, "status": "draft", "markdown": "\n".join(lines)}
