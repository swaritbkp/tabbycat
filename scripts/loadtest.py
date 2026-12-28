"""Load test: a room of people all doing the whole conversation at once, against a real server on Postgres with
two workers (the production set-up). Prints p50, p95 and p99 per turn, turns a second and errors.

Each person has their own connection (as each phone does) and reads for 1.5 to 4 seconds before the next tap.
--think 0 removes the reading time to find the most turns a second the server can take.

    DATABASE_URL=postgresql://... python3 scripts/loadtest.py --people 300
The model is off (no gateway key), so this measures Hello60 itself, not the model provider.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import random
import socket
import statistics
import subprocess
import sys
import time

import httpx

SCRIPT = [{"action": "hello"}, {"action": "hello_start"}, {"text": "31"}, {"text": "about 60k a month"},
          {"text": "15k"}, {"text": "3 lakh"}, {"text": "60"}, {"action": "equity", "value": "not_sure"},
          {"action": "confirm"}, {"action": "coach_no"}, {"text": "how much emergency fund do I need?"},
          {"text": "what if I save 10k more and stop at 55?"}, {"action": "goal"},
          {"action": "goal_kind", "value": "education"}, {"text": "25 lakh"}, {"action": "say", "value": "15"}]


async def person(base: str, lat: list[float], errors: list[str], think: float) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        await _person(c, lat, errors, think)


async def _person(c: httpx.AsyncClient, lat: list[float], errors: list[str], think: float) -> None:
    await asyncio.sleep(random.uniform(0, 5 if think else 0))   # people don't all scan the QR in the same second
    try:
        r = await c.post("/sessions?event_id=load")
        sid = r.json()["session_id"]
    except Exception as e:  # noqa: BLE001 - counted, not raised
        errors.append(type(e).__name__)
        return
    for step in SCRIPT:
        t = time.perf_counter()
        try:
            r = await c.post(f"/sessions/{sid}/turn", json=step)
            if r.status_code != 200:
                errors.append(str(r.status_code))
        except Exception as e:  # noqa: BLE001
            errors.append(type(e).__name__)
        lat.append(1000 * (time.perf_counter() - t))
        await asyncio.sleep(random.uniform(1.5, 4.0) * think)   # a person reads before tapping


async def main(base: str, people: int, think: float) -> dict:
    lat: list[float] = []
    errors: list[str] = []
    t = time.perf_counter()
    await asyncio.gather(*(person(base, lat, errors, think) for _ in range(people)))
    wall = time.perf_counter() - t
    q = statistics.quantiles(lat, n=100)
    from collections import Counter
    return {"people": people, "turns": len(lat), "errors": dict(Counter(errors)), "seconds": round(wall, 1),
            "turns_per_second": round(len(lat) / wall), "p50_ms": round(q[49]), "p95_ms": round(q[94]),
            "p99_ms": round(q[98]), "max_ms": round(max(lat))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--people", type=int, default=200)
    ap.add_argument("--workers", default="2")
    ap.add_argument("--think", type=float, default=1.0)
    a = ap.parse_args()
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    env = {**os.environ, "HELLO60_NO_DOTENV": "1", "HELLO60_UPKEEP": "0", "FI_GATEWAY_KEY": "", "FI_API_KEY": "",
           "HELLO60_RATE_IP_PER_MIN": "100000", "HELLO60_RATE_CREATE_PER_HOUR": "100000"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "hello60.app:app", "--port", str(port), "--workers",
                             a.workers, "--log-level", "warning"], env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        print(asyncio.run(main(f"http://127.0.0.1:{port}", a.people, a.think)))
    finally:
        proc.terminate()
