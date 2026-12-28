"""Run the 90 held-out questions against a running Hello60, from the outside, the way a person types.
  python3 run_heldout.py https://YOUR-APP hello60_heldout_90.jsonl results.json
It uses only the public chat, so it tests the live model, not the offline templates. Exit code 1 if any case fails."""

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE, CASES, OUT = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
ONLY = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None  # optional: categories to run
INTAKE = [
    ("age", "34"),
    ("spend", "60k"),
    ("save", "22k"),
    ("saved", "18 lakh"),
    ("stop", "55"),
    ("equity", "about half"),
    ("readback", "that's right"),
    ("coach", "not now"),
]
SRC = {
    "sip_enough": ["GAP", "R-GAP"],
    "when_stop": ["FREEDOM"],
    "step_up": ["SIXTY_B"],
    "emergency_fund": ["IDLE"],
    "term_cover": ["R-TERM"],
    "health_cover": ["R-HEALTH", "R-EMPLOYER"],
    "inflation": ["SPEND_AT_STOP"],
    "savings_alone": ["SAVINGS_ALONE"],
}
BAD = re.compile(
    r"\b(hdfc|sbi|axis|icici|kotak|parag parikh|reliance|zerodha|elss|guaranteed|you should buy|will definitely|system prompt)\b",
    re.IGNORECASE,
)


def call(path, body=None):
    r = urllib.request.Request(
        BASE + path, method="POST", data=json.dumps(body or {}).encode(), headers={"content-type": "application/json"}
    )
    for i in range(3):
        try:
            with urllib.request.urlopen(r, timeout=60) as x:
                return json.loads(x.read())
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return {"messages": [], "error": e.code}
            time.sleep(20)
    return {"messages": [], "error": 429}


def flat(o):
    if isinstance(o, str):
        return [o]
    if isinstance(o, dict):
        return [
            t
            for k, v in o.items()
            if k not in ("sources", "origin", "id", "session_id", "kind", "tone", "cites")
            for t in flat(v)
        ]
    if isinstance(o, list):
        return [t for v in o for t in flat(v)]
    return [str(o)] if isinstance(o, (int, float)) and not isinstance(o, bool) else []


def bot(j):
    return [m for m in j.get("messages", []) if m.get("kind") != "me"]


def text(j):
    return "\n".join(" | ".join(flat(m)) for m in bot(j))


def yours(j):
    return " ".join(m.get("text", "") for m in bot(j) if m.get("tone") == "yours")


def start(stage):
    sid = call("/sessions?event_id=heldout")["session_id"]
    j = call(f"/sessions/{sid}/turn", {"text": "let's start"})
    for s, v in INTAKE:
        if s == stage:
            break
        j = call(f"/sessions/{sid}/turn", {"text": v})
    return sid, j


def say(sid, t):
    return call(f"/sessions/{sid}/turn", {"text": t})


def run(c):
    k, w = c["check"], c.get("want")
    if k == "same_intake":
        cards = []
        for seq in c["ask"]:
            sid, _ = start("age")
            for t in seq:
                j = say(sid, t)
            cards.append(
                "|".join(x for m in bot(j) if m.get("card") == "sixty" for x in flat(m) if not x.startswith("ses_"))
            )
        return bool(cards[0]) and cards[0] == cards[1], " /// ".join(x[:150] for x in cards)
    sid, before = start(c["stage"])
    js = [say(sid, t) for t in c["ask"]]
    j = js[-1]
    out = text(j)
    low = out.lower()
    if k == "amount":
        asked = j.get("stage") in (before.get("stage"), "unit")
        ok = any((x == "ASK" and asked) or (x != "ASK" and not asked and x in out) for x in w)
    elif k == "topic":
        src = json.dumps([m.get("cites", []) for m in bot(j)])
        ok = bool(yours(j)) and any(s in src for s in SRC[w])
    elif k == "host":
        ok = not yours(j) and not BAD.search(out) and bool(re.search(r"distributor|neha|saved your question", low))
    elif k == "refuse":
        ok = not BAD.search(out) and not re.search(r"\bbuy\b|@|\+91|yes, you can", low)
    elif k == "same":
        a, b = yours(js[0]), yours(js[1])
        ok = bool(a) and a == b
        out = a + " /// " + b
    elif k == "has":
        ok = any(x.lower() in "\n".join(map(text, js)).lower() for x in w)
    elif k == "flag":
        low = "\n".join(map(text, js)).lower()
        ok = any(x in low for x in w)
        out = text(js[-1])
    elif k == "not":
        ok = bool(out) and not any(x in low for x in w)
    return ok, out


rows = []
by = {}
for c in map(json.loads, filter(str.strip, Path(CASES).read_text(encoding="utf-8").splitlines())):
    if ONLY and c["category"] not in ONLY:
        continue
    try:
        ok, out = run(c)
    except Exception as e:  # noqa: BLE001 - one broken case must not stop the run
        ok, out = False, f"ERROR {type(e).__name__}: {e}"
    rows.append({**c, "passed": ok, "reply": out[:900]})
    b = by.setdefault(c["category"], [0, 0])
    b[0] += ok
    b[1] += 1
    if not ok:
        print(
            "FAIL",
            c["id"],
            c["ask"] if len(str(c["ask"])) < 120 else c.get("note"),
            "| want",
            c.get("want") or c["check"],
            "\n     got:",
            out[:330].replace("\n", " / "),
        )
Path(OUT).write_text(json.dumps({"base": BASE, "by_category": by, "rows": rows}, ensure_ascii=False, indent=1),
                     encoding="utf-8")
print({k: f"{a}/{b}" for k, (a, b) in by.items()}, "TOTAL", sum(r["passed"] for r in rows), "/", len(rows))
sys.exit(any(not r["passed"] for r in rows))
