"""Phone screens (T-10): the page, its security headers, the boot data, static files and the size budget."""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from hello60.app import app

client = TestClient(app)
STATIC = Path(__file__).resolve().parent.parent / "hello60" / "static"


def boot(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="boot">(.*?)</script>', html, re.DOTALL).group(1))


def test_page_loads_with_strict_security_headers():
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "style-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"


def test_boot_data_has_host_topics_disclaimers_and_samples():
    b = boot(client.get("/e/talk-dec30").text)
    assert b["event_id"] == "talk-dec30" and b["host"] and b["host_label"]
    assert len(b["topics"]) == 8 and all(t["id"] and t["title"] for t in b["topics"])
    assert b["disclaimers"] and b["consent"] and b["max_questions"] >= 1
    assert len(b["samples"]) == 17 and {"id", "name", "about"} <= set(b["samples"][0])


def test_boot_json_cannot_break_out_of_its_script_tag(monkeypatch):
    from hello60 import settings
    monkeypatch.setattr(settings, "HOST_NAME", "</script><script>alert(1)</script>")
    html = client.get("/").text
    assert "<script>alert(1)" not in html
    assert boot(html)["host"] == "</script><script>alert(1)</script>"


def test_event_ids_are_checked():
    assert client.get("/e/bad%20id!").status_code == 404
    assert client.get("/e/" + "x" * 41).status_code == 404


def test_static_files_are_served():
    for path in ["/static/app.js", "/static/app.css", "/static/fonts/anek-latin.woff2", "/static/fonts/anek-rupee.woff2"]:
        assert client.get(path).status_code == 200, path


def test_no_inline_styles_or_scripts_that_the_policy_would_block():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert ' style="' not in js and " style=" not in html
    assert "onclick=" not in js and "onclick=" not in html            # handlers are attached in JS, not in markup
    assert "eval(" not in js and "new Function" not in js


def test_first_load_is_under_the_300_kb_budget():
    files = ["index.html", "app.css", "app.js", "fonts/anek-latin.woff2", "fonts/anek-rupee.woff2"]
    total = sum((STATIC / f).stat().st_size for f in files)
    assert total < 300_000, total
    assert (STATIC / "fonts" / "OFL.txt").exists()                    # font licence ships with the font


def test_result_carries_the_step_up_range_for_the_switch():
    sid = client.post("/sessions/demo/riya").json()["session_id"]
    r = client.post(f"/sessions/{sid}/confirm").json()
    assert r["age"] == 26 and r["stop_age"] == 45
    assert r["freedom_step_up_earliest"] == 49 and r["freedom_step_up_latest"] == 60
    assert r["freedom_earliest"] == 63 and r["freedom_latest"] is None
    assert round(r["extra_monthly"]) == 109942 and r["gap_today"] > 0


def test_scripts_are_compressed_for_slow_phones():
    r = client.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
