"""Deeper look: risk profile, what you own, and portfolio facts (optional; config/risk_profile.yaml).

Risk profile = the lower of
  capacity     what the plan can absorb, scored from answers Hello60 already has (years to goal, income type,
               dependants, emergency fund, EMIs). Nothing is asked twice; an unknown scores the middle.
  willingness  what the person can live with: six questions adapted from Grable and Lytton (1999).
The equity range for each profile goes only to the host's brief; the person hears whether their mix sits above,
inside or below it, never a target.

Holdings come from a tap list with rough amounts, or from a CAS statement (CAMS, KFintech, NSDL, CDSL) read once in
memory with casparser. From a statement only scheme names, category, plan type, value and the statement date are
kept; PAN, name, email, phone, address, folio numbers, nominees, transactions, the file and the password are dropped.
Portfolio facts are facts: mix, concentration, overlap by category, plan types. No picks, no switch advice.
"""
from __future__ import annotations

import io
import re
import threading
from dataclasses import asdict, dataclass, field
from functools import lru_cache

import yaml

from . import calc, settings

ASSET_CLASSES = ("equity", "debt", "gold", "other", "mixed")
ISSUERS = {"CAMS": "CAMS", "KFINTECH": "KFintech", "NSDL": "NSDL", "CDSL": "CDSL"}


@lru_cache
def cfg() -> dict:
    return yaml.safe_load((settings.ROOT / "config" / "risk_profile.yaml").read_text(encoding="utf-8"))


def questions() -> list[dict]:
    return cfg()["willingness"]


def holding_kinds() -> list[tuple[str, str, str]]:
    return [tuple(x) for x in cfg()["holdings"]]


# ---------------------------------------------------------------- risk profile

def capacity(p: calc.Person) -> tuple[int, list[str]]:
    """0 to 100, and the parts that were unknown (scored in the middle, so nothing is assumed either way)."""
    c, unknown, score = cfg()["capacity"], [], 0
    years = max(0, p.stop_age - p.age)
    score += next(pts for at_least, pts in c["years_to_goal"] if years >= at_least)
    if p.income_type is None:
        unknown.append("income type")
    score += c["income_type"][p.income_type or "unknown"]
    dep = ("unknown" if p.dependants is None else "none" if p.dependants == 0 else
           "some" if p.dependants <= 2 else "many")
    if dep == "unknown":
        unknown.append("dependants")
    score += c["dependants"][dep] - c["household_penalty"].get(p.household or "", 0)
    if p.liquid_cash is None:
        unknown.append("emergency fund")
        score += c["emergency"]["unknown"]
    else:
        i = calc.idle_cash(p)
        score += c["emergency"]["met" if i["short"] == 0 else
                               "short_some" if p.liquid_cash >= i["target_lo"] / 2 else "short_most"]
    if p.emis is None:
        unknown.append("EMIs")
        score += c["emi_unknown"]
    else:
        share = p.emis / p.monthly_spend if p.monthly_spend else 1.0
        score += next(pts for upto, pts in c["emi_share"] if share <= upto)
    return max(0, min(100, score)), unknown


def willingness(answers: dict[str, str]) -> int | None:
    """0 to 100 from the answers given; None if fewer than four of the six were answered."""
    pts = []
    for q in questions():
        hit = next((p for oid, _, p in q["options"] if oid == answers.get(q["id"])), None)
        if hit is not None:
            pts.append(hit)
    if len(pts) < 4:
        return None
    return round((sum(pts) - len(pts)) / (3 * len(pts)) * 100)


def profile_for(score: int) -> dict:
    return next(x for x in cfg()["profiles"] if score < x["upto"])


@dataclass
class RiskResult:
    profile: str
    name: str
    means: str
    score: int
    capacity: int
    willingness: int
    set_by: str                       # "capacity", "willingness" or "both"
    equity_now: float                 # share in equity the plan uses now (tapped, or 100 minus age)
    equity_range: list[float]         # host's brief only
    fit: str                          # "above", "inside", "below"
    unknown: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def risk(p: calc.Person, answers: dict[str, str], equity_now: float | None = None) -> RiskResult | None:
    w = willingness(answers)
    if w is None:
        return None
    c, unknown = capacity(p)
    final = min(c, w)
    prof = profile_for(final)
    eq = equity_now if equity_now is not None else (p.equity_share if p.equity_share is not None
                                                     else calc.default_equity_share(p.age))
    lo, hi = prof["equity"]
    flags = []
    if answers.get("fall20") in ("sell_all", "sell_some"):
        flags.append("would sell in a fall")
    if answers.get("sip_fall") in ("stop", "pause"):
        flags.append("would stop or pause SIPs in a fall")
    if answers.get("watching") == "sleep":
        flags.append("losses cost sleep")
    if w - c >= 25:
        flags.append("willing to take more risk than the plan can absorb")
    if c - w >= 25:
        flags.append("more cautious than the plan needs")
    return RiskResult(profile=prof["id"], name=prof["name"], means=prof["means"], score=final, capacity=c,
                      willingness=w, set_by="both" if abs(c - w) < 3 else "capacity" if c < w else "willingness",
                      equity_now=round(eq, 4), equity_range=[lo, hi],
                      fit="above" if eq > hi + 1e-9 else "below" if eq < lo - 1e-9 else "inside",
                      unknown=unknown, flags=flags)


# ---------------------------------------------------------------- holdings and portfolio facts

SUB = [  # (pattern in scheme name, sub-category, asset class); first match wins
    ((r"\bliquid|overnight|money market|ultra short|low duration|short duration|gilt|corporate bond|banking and psu|"
     r"credit risk|dynamic bond|medium duration|long duration|floater|debt|income fund|bond fund|target maturity"),
     "debt", "debt"),
    (r"\bgold|silver|precious", "gold and silver", "gold"),
    (r"arbitrage", "arbitrage", "debt"),
    (r"balanced advantage|dynamic asset|multi asset|hybrid|equity savings|balanced|retirement|children",
     "hybrid", "mixed"),
    (r"small ?cap", "small cap", "equity"),
    (r"mid ?cap|emerging", "mid cap", "equity"),
    (r"large (and|&) mid", "large and mid cap", "equity"),
    (r"large ?cap|bluechip|blue chip|top 100|focused 30", "large cap", "equity"),
    (r"flexi ?cap|multi ?cap|focused|value|contra|dividend yield", "flexi and multi cap", "equity"),
    (r"elss|tax saver|tax saving|long term equity", "ELSS", "equity"),
    (r"index|nifty|sensex|etf", "index", "equity"),
    (r"international|global|us equity|nasdaq|overseas|world", "international", "equity"),
    ((r"sector|thematic|infra|pharma|healthcare|technology|banking|consumption|psu|energy|manufacturing|"
     r"innovation|business cycle|quant"), "sector or theme", "equity"),
]


@dataclass
class Holding:
    name: str                          # scheme or kind name; never a folio, PAN or person's detail
    kind: str                          # mf, shares, fd, ... or a sub-category for statement funds
    asset: str                         # equity, debt, gold, other, mixed
    value: float | None
    plan: str | None = None            # "direct", "regular" or None


def classify(name: str, fund_type: str | None = None) -> tuple[str, str]:
    low = name.lower()
    for pat, sub, asset in SUB:
        if re.search(pat, low):
            return sub, asset
    if fund_type and fund_type.upper() == "DEBT":
        return "debt", "debt"
    if fund_type and fund_type.upper() == "EQUITY":
        return "other equity", "equity"
    return "not known", "mixed"


def clean_name(name: str) -> str:
    """Scheme names are shown back to the person: printable, short, no digits runs that could be folio numbers."""
    s = re.sub(r"[^\w &().,'/+-]", " ", name or "")
    s = re.sub(r"\(?\b(folio|pan|isin|advisor|arn|registrar)\b.*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d{6,}\b", "", s)
    return re.sub(r"\s+", " ", s).strip()[:80] or "A fund"


def plan_of(name: str) -> str:
    return "direct" if re.search(r"\bdirect\b", name, re.IGNORECASE) else "regular"


def facts(holdings: list[Holding], equity_tapped: float | None = None) -> dict:
    """Portfolio facts. Values in rupees; shares of the known total. Unknown amounts are counted, not guessed."""
    known = [h for h in holdings if h.value]
    total = sum(h.value for h in known)
    by_asset = {a: sum(h.value for h in known if h.asset == a) for a in ASSET_CLASSES}
    share = {a: (v / total if total else 0.0) for a, v in by_asset.items()}
    funds = [h for h in known if h.plan]
    by_sub: dict[str, int] = {}
    for h in funds:
        by_sub[h.kind] = by_sub.get(h.kind, 0) + 1
    biggest = max(known, key=lambda h: h.value) if known else None
    fund_total = sum(h.value for h in funds)
    small_mid = sum(h.value for h in funds if h.kind in ("small cap", "mid cap"))
    return {
        "total": round(total), "count": len(holdings), "amounts_missing": len(holdings) - len(known),
        "by_asset": {a: round(v) for a, v in by_asset.items() if v}, "share": {a: round(v, 4) for a, v in share.items() if v},
        "equity_share": round(share["equity"], 4) if total and not by_asset["mixed"] else None,
        "equity_share_floor": round(share["equity"], 4) if total else None,
        "equity_tapped": equity_tapped,
        "biggest": {"name": biggest.name, "share": round(biggest.value / total, 4)} if biggest and total else None,
        "funds": len(funds), "direct": sum(1 for h in funds if h.plan == "direct"),
        "regular": sum(1 for h in funds if h.plan == "regular"),
        "same_category": {k: n for k, n in sorted(by_sub.items()) if n >= 3 and k not in ("debt", "not known")},
        "small_mid_share": round(small_mid / fund_total, 4) if fund_total else None,
    }


def from_taps(amounts: dict[str, float | None]) -> list[Holding]:
    kinds = {k: (label, asset) for k, label, asset in holding_kinds()}
    return [Holding(name=kinds[k][0], kind=k, asset=kinds[k][1], value=v) for k, v in amounts.items() if k in kinds]


# ---------------------------------------------------------------- CAS statement

class StatementProblem(Exception):
    """A statement we couldn't read. The message is safe to show the person."""


def _parse(data: bytes, password: str):
    import casparser
    return casparser.read_cas_pdf(io.BytesIO(data), password)


def _pages(data: bytes, password: str) -> int:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data, password=password or None)
    try:
        return len(doc)
    finally:
        doc.close()


def read_statement(data: bytes, password: str) -> tuple[list[Holding], str | None, str]:
    """Holdings, the statement date and its issuer, from a CAS PDF held in memory. Raises StatementProblem."""
    lim = cfg()["statement"]
    if not data.startswith(b"%PDF-"):
        raise StatementProblem("That file isn't a PDF. Please upload the statement PDF as it came by email.")
    if len(data) > lim["max_bytes"]:
        raise StatementProblem("That file is too large for a statement. Please upload the PDF as it came by email.")
    box: dict = {}

    def work() -> None:
        try:
            if _pages(data, password) > lim["max_pages"]:
                raise StatementProblem("That statement is longer than I can read here. A summary statement works best.")
            box["cas"] = _parse(data, password)
        except StatementProblem as e:
            box["err"] = e
        except Exception as e:  # noqa: BLE001 - map every reader failure to a plain message
            box["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(lim["timeout_s"])
    if t.is_alive():
        raise StatementProblem("Reading that statement took too long. A summary statement usually works.")
    if "err" in box:
        e = box["err"]
        if isinstance(e, StatementProblem):
            raise e
        name = type(e).__name__.lower()
        if "password" in name or "password" in str(e).lower():
            raise StatementProblem("That password didn't open the statement. CAMS and KFintech statements use the "
                                   "password you set when asking for them; NSDL and CDSL use your PAN in capitals "
                                   "followed by your birth date.") from None
        raise StatementProblem("I couldn't read that as a CAS statement from CAMS, KFintech, NSDL or CDSL. You can "
                               "tell me what you own instead.") from None
    return _holdings(box["cas"])


def _holdings(cas) -> tuple[list[Holding], str | None, str]:
    out: list[Holding] = []
    period = getattr(cas, "statement_period", None)
    as_of = getattr(period, "to", None) if period else None
    ft = getattr(cas, "file_type", None)
    raw = str(getattr(ft, "name", None) or getattr(ft, "value", None) or ft or "").upper()
    issuer = next((v for k, v in ISSUERS.items() if k in raw), "CAS")
    for folio in getattr(cas, "folios", None) or []:                          # CAMS, KFintech
        for sch in folio.schemes:
            if not sch.valuation or not sch.valuation.value:
                continue
            name = clean_name(sch.scheme)
            sub, asset = classify(name, sch.type)
            out.append(Holding(name=name, kind=sub, asset=asset, value=float(sch.valuation.value), plan=plan_of(name)))
    for acc in getattr(cas, "accounts", None) or []:                          # NSDL, CDSL
        eq = sum(float(e.value) for e in acc.equities if e.value)
        if eq:
            out.append(Holding(name="Shares in your demat account", kind="shares", asset="equity", value=eq))
        for mf in acc.mutual_funds:
            if not mf.value:
                continue
            name = clean_name(mf.name or "A fund")
            sub, asset = classify(name, mf.type)
            out.append(Holding(name=name, kind=sub, asset=asset, value=float(mf.value), plan=plan_of(name)))
        bonds = sum(float(b.value) for b in getattr(acc, "bonds", []) or [] if b.value)
        if bonds:
            out.append(Holding(name="Bonds", kind="bonds", asset="debt", value=bonds))
    nps = getattr(cas, "nps", None)
    if nps and nps.value:
        out.append(Holding(name="NPS", kind="nps", asset="mixed", value=float(nps.value)))
    if not out:
        raise StatementProblem("That statement opened but showed no holdings with a value. You can tell me what you "
                               "own instead.")
    return out, str(as_of) if as_of else None, issuer
