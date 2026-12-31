"""The host's brief, laid out on the six-step planning process. Deterministic template, no model.

Every number cites a calc id and every fact a rule id. Steps 1 to 3 (understand, goals, analyse) are filled
from what the person confirmed and said; steps 4 to 6 are the host's, so the brief only frames them. For a
distributor or RM host the brief is facts and questions only: no advice and no plan.
"""
from __future__ import annotations

from . import calc, coach, memory, settings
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
    cash = []
    unknown = "not given"
    if checked and p.liquid_cash is not None:
        i = calc.idle_cash(p)
        state = (f"short by about {words_inr(i['short'])}" if i["short"] > 0
                 else f"about {words_inr(i['idle'])} beyond it" if i["idle"] > 0 else "within it")
        cash.append(f"{i['months']} months for their situation (household: "
                    f"{(calc.household(p) or unknown).replace('_', ' ')}; income: "
                    f"{(p.income_type or unknown).replace('_', ' ')}) is about {calc.target_text(i)}; "
                    f"they are {state}. [IDLE]")
    d = calc.debt_check(p)
    if checked and d["no_income"]:
        cash.append("they said take-home pay is zero right now. [DEBT]")
    elif checked and d["ratio"] is not None and p.emis:
        cash.append(f"EMIs are about {round(100 * d['ratio'])}% of take-home: {d['level']}. [DEBT]")
    if d["negative_surplus"]:
        cash.append(f"spending (EMIs included) and saving exceed take-home by about {words_inr(-d['surplus'])} a "
                    "month. [DEBT]")
    lines["cash_flow"] = ("- **Cash flow and emergency fund:** " + " ".join(cash) if cash else
                          "- **Cash flow and emergency fund:** not checked. Ask about cash in hand, EMIs and how "
                          "steady the income is.")
    if checked:
        c = calc.cover_check(p)
        t = c["term"]
        if not t["known"]:
            term = "dependants not given, so no term estimate: ask"
        elif t["years"]:
            term = (f"term need about {words_inr(t['need'])} by the needs method ({t['years']} years of family "
                    "support), " + ("current cover not given" if t["gap"] is None
                                    else f"gap about {words_inr(t['gap'])}"))
        else:
            term = f"no dependants; loans to cover {words_inr(t['loans'])}"
        if t["hlv"]:
            term += f"; life value check {words_inr(t['hlv'])}"
        h = c["health"]
        if not h["known"]:
            health = "city or family not given, so no health suggestion: ask"
        elif not h["covers_known"]:
            health = f"health suggestion {words_inr(h['suggested'])}; current cover not given"
        else:
            health = "; ".join(c["health_flags"]) or "health cover meets the suggestion for their city and family"
        lines["protection"] = (f"- **Protection:** {term}; {health}. [COVER]")
    else:
        lines["protection"] = ("- **Protection:** not checked. Ask about dependants, term cover and health cover.")
    lines["goals"] = (f"- **Goals and investing:** saving {words_inr(p.monthly_saving)} a month; gap at {p.stop_age} "
                 f"about {words_inr(g['gap_today'])} in today's rupees"
                 + (f", or about {words_inr(g['extra_monthly'])} more a month." if g["gap"] > 0 else ", none.")
                 + " [GAP]")
    lines["retirement"] = ("- **Retirement:** "
                           + ("savings may already cover life to 90 at low returns; focus on protecting them. "
                              if "already_free" in sig else "")
                           + f"spending of {words_inr(sp['today'])} a month"
                           + (f" ({words_inr(sp['retire_base_today'])} once child costs end)" if sp["child_costs_end"]
                              else "")
                           + f" may cost about {words_inr(sp['future'])} a month at {p.stop_age}, with health costs "
                             f"rising faster than the rest."
                           + (" A yearly step-up moves their freedom age noticeably." if "step_up_helps" in sig else "")
                           + " [SPEND_AT_STOP]")
    lines["tax"] = ("- **Tax:** Hello60 answers no tax questions. Ask: "
                    + coach.knowledge()["meeting_questions"]["tax"])
    lines["estate"] = ("- **Nominations and will:** "
                 + ("they have dependants; check nominees on PF, bank and investments." if "has_dependants" in sig
                    else "ask whether nominees are up to date."))
    return lines


LABELS = {"age": "age", "spend": "home spend", "save": "monthly saving", "saved": "savings so far",
          "stop": "stop age", "equity": "share in equity"}
_EQ = {"hardly_any": "hardly any", "about_a_quarter": "about a quarter", "about_half": "about half", "most": "most",
       "not_sure": "not sure"}


def since_last_visit(s: Session) -> dict[str, tuple[dict, dict]]:
    """For someone back by code or phone: each confirmed answer that differs from what memory held, old beside new."""
    last = (s.memory or {}).get("last") or {}
    if not last or not s.answers_confirmed:
        return {}
    now = memory.facts_from_draft(s.draft)
    return {k: (last["facts"][k], now[k]) for k in memory.SLOTS
            if k in (last.get("facts") or {}) and k in now and last["facts"][k] != now[k]}


def _fact_words(k: str, v: dict) -> str:
    if k == "equity":
        return _EQ.get(str(v.get("value")), "not sure")
    if k in ("age", "stop"):
        return str(v["value"])
    return words_inr(v["value"]) + {"month": " a month", "year": " a year"}.get(v.get("period", ""), "")


def _day(iso: str | None) -> str:
    from datetime import datetime
    try:
        d = datetime.fromisoformat(str(iso))
    except ValueError:
        return "their last visit"
    return f"{d.day} {d:%b}"


def _return_lines(s: Session) -> list[str]:
    """The returning prospect, opened on what changed: memory turned into a reason to call."""
    mem = s.memory or {}
    last = mem.get("last")
    if not mem.get("loaded") or not last:
        return []
    out = ["", "## Since their last visit (from Omega Memory, kept with their consent)"]
    changed = since_last_visit(s)
    for k, (old, new) in changed.items():
        when = _day((last.get("since") or {}).get(k))
        if k in ("spend", "save", "saved") and old.get("period") == new.get("period"):
            diff = new["value"] - old["value"]
            per = {"month": " a month", "year": " a year"}.get(new.get("period", ""), "")
            out.append(f"- {LABELS[k].capitalize()} {'up' if diff > 0 else 'down'} {words_inr(abs(diff))}{per} since "
                       f"{when}: {_fact_words(k, old)} then, {_fact_words(k, new)} now.")
        else:
            out.append(f"- {LABELS[k].capitalize()}: {_fact_words(k, old)} on {when}, {_fact_words(k, new)} now.")
    if not changed:
        out.append(f"- Their six answers are the same as on {_day(last.get('at') or next(iter((last.get('since') or {}).values()), None))}.")
    ex = last.get("extras") or {}
    p = ex.get("pledge")
    if p:
        out.append(f"- Saving promise from last time: raise saving by {round(100 * float(p['pct']))}% each "
                   f"{p['month']}. Ask how it went.")
    for g in ex.get("goals") or []:
        label = calc.GOALS.get(g["kind"], {}).get("label", g["kind"].replace("_", " "))
        out.append(f"- Goal from last time: {label.lower()}, {words_inr(g['cost'])} in today's money, in {g['years']} years.")
    if ex.get("dependants"):
        d = ex["dependants"]
        out.append(f"- Family: {d['count']} dependent child{'ren' if d['count'] != 1 else ''}"
                   + (f", youngest aged {d['youngest_age']}." if d.get("youngest_age") is not None else "."))
    if ex.get("city"):
        out.append(f"- City: {ex['city'].get('name', 'not named')} ({ex['city']['tier'].replace('tier2', 'tier 2')}).")
    out.append("- Open the call with what changed; it's why they came back.")
    return out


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
    ]
    lines += _return_lines(s)
    lines += [
        "",
        "## 2. Their goals and concerns, in their words",
    ]
    if not s.questions:
        lines.append("- No question of their own yet.")
    for q in s.questions:
        lines.append(f'- Asked: "{q["text"]}" (answered on topic: {q["topic"]})' if q.get("topic")
                     else f'- Asked: "{q["text"]}" (for you to answer)')
    cues = coach.knowledge().get("cues") or {}
    for cid in s.cues:
        if cid in cues:
            lines.append(f'- Raised themselves: {cues[cid]["label"]} ("{s.quotes.get(cid, "")}").')
    if s.lang == "hinglish":
        lines.append("- Wrote in Hinglish: the coach answered in Hinglish; consider the same in the meeting.")
    for d in s.discovery:
        said = "skipped" if d["skipped"] else f'"{d["answer"]}"'
        lines.append(f'- {d["question"]} {said}')
        lines.append(f'  - Why it was asked: {d["why"]}')
    lines += [
        "",
        "## 3. What Hello60 showed them",
        (f"- Wealth at 60, today's rupees: {words_inr(a['low'])} to {words_inr(a['high'])} as now; "
         f"{words_inr(b['low'])} to {words_inr(b['high'])} with a 10% yearly step-up. [SIXTY_A, SIXTY_B]"),
        ("- Freedom age: after 75 at today's saving. [FREEDOM]" if f["earliest"] is None else
         f"- Freedom age: {_age(f['earliest'])} to {_age(f['latest'])}. [FREEDOM]"),
        *([(f"- After tax if all withdrawn at 60 (draft, cautious): {words_inr(t['low'])} to "
             f"{words_inr(t['high'])}. [SIXTY_TAX]")] if settings.AFTER_TAX and (t := calc.sixty_after_tax(p)) else []),
        "",
        "### By planning area",
        *_area_lines(s),
    ]
    if s.second_look:
        lines += ["", f"### {prof['check_name']}"]
        for item in s.second_look:
            lines.append(f"- {item['list'].upper()}: {item['text']} [{', '.join(item['cites'])}]")
    lines += _deep_lines(s)
    lines += _plan_lines(s)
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


def _plan_lines(s) -> list[str]:
    """Goals they mapped and the promise they made to future them, in their words and choices."""
    p = s.plans or {}
    if not (p.get("goals") or p.get("promise")):
        return []
    out = ["", "### What they planned themselves"]
    for g in p.get("goals", []):
        out.append(f"- Goal: {g['label']} in {g['years']} years, {words_inr(g['cost_today'])} today; about "
                   f"{words_inr(g['monthly_low'])} to {words_inr(g['monthly_high'])} a month. [GOAL]")
    if p.get("promise"):
        pr = p["promise"]
        out.append(f"- Promise to future me: raise saving {round(100 * pr['step_up'])}% a year from {pr['month']}. "
                   "Their own commitment; help them keep it, don't sell against it. [PROMISE, R-SAVE-MORE-TOMORROW]")
    return out


def _deep_lines(s) -> list[str]:
    """The optional deeper look: risk profile with the profile's usual equity range (host only), holdings facts."""
    d = s.deep or {}
    r, f = d.get("risk"), d.get("facts")
    if not r and not f:
        return []
    out = ["", "### Deeper look (they chose it)"]
    if r:
        lo, hi = r["equity_range"]
        out += [(f"- Risk profile: {r['name']} (capacity {r['capacity']}, willingness {r['willingness']}; set by "
                f"{r['set_by']}). [R-RISK-FINAL]"),
                (f"- Equity now about {round(100 * r['equity_now'])}%; this profile usually holds {round(100 * lo)}% to "
                f"{round(100 * hi)}%, so {r['fit']} the range. They were told the comparison, not the range."),
                *[f"- Watch: {x}." for x in r["flags"]],
                *([f"- Scored in the middle (unknown): {', '.join(r['unknown'])}."] if r.get("unknown") else [])]
    if f:
        src = "their CAS statement" + (f" ({d['statement']['issuer']}, {d['statement']['as_of']})" if d.get("statement")
                                       else "") if d.get("source") == "your_statement" else "what they tapped"
        mix = ", ".join(f"{ {'mixed': 'mix not known'}.get(k, k)} {round(100 * v)}%" for k, v in sorted(f["share"].items(), key=lambda kv: -kv[1]))
        out += [f"- Holdings from {src}: {words_inr(f['total'])} in {f['count']} items; {mix or 'no amounts given'}."]
        if f.get("funds"):
            out.append(f"- Funds: {f['funds']} ({f['direct']} direct, {f['regular']} regular).")
        out += [f"- {n} funds in {cat}: likely overlap." for cat, n in f["same_category"].items()]
        if f.get("small_mid_share") and f["small_mid_share"] >= 0.30:
            out.append(f"- Small and mid cap: {round(100 * f['small_mid_share'])}% of funds.")
        if d.get("used"):
            out.append("- They chose to use the statement's figures for Sixty.")
    return out
