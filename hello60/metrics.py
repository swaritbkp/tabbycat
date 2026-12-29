"""Live counters in the Prometheus text format, at GET /metrics (host token).

Small on purpose: no client library, thread-safe, labels from a fixed set (never personal data, never free
text). What a host or an on-call engineer needs at an event: how many turns, where people stop, how often the
model was skipped or failed, how often a policy check blocked a reply, how many bookings, and how slow turns are.
"""
from __future__ import annotations

import threading
from collections import defaultdict

_lock = threading.Lock()
_all: list[Counter | Histogram] = []


class Counter:
    def __init__(self, name: str, help_text: str) -> None:
        self.name, self.help = name, help_text
        self.values: dict[tuple, float] = defaultdict(float)
        _all.append(self)

    def inc(self, n: float = 1, **labels: str) -> None:
        key = tuple(sorted((k, str(v)) for k, v in labels.items()))
        with _lock:
            self.values[key] += n

    def get(self, **labels: str) -> float:
        return self.values.get(tuple(sorted((k, str(v)) for k, v in labels.items())), 0.0)

    def render(self) -> list[str]:
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} counter"]
        for key, v in sorted(self.values.items()):
            out.append(f"{self.name}{_labels(key)} {v:g}")
        return out


class Histogram:
    def __init__(self, name: str, help_text: str, buckets: tuple[float, ...]) -> None:
        self.name, self.help, self.buckets = name, help_text, buckets
        self.counts = [0] * (len(buckets) + 1)
        self.total, self.n = 0.0, 0
        _all.append(self)

    def observe(self, v: float) -> None:
        with _lock:
            i = next((i for i, b in enumerate(self.buckets) if v <= b), len(self.buckets))
            self.counts[i] += 1
            self.total += v
            self.n += 1

    def render(self) -> list[str]:
        out = [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} histogram"]
        running = 0
        for b, c in zip(self.buckets, self.counts, strict=False):
            running += c
            out.append(f'{self.name}_bucket{{le="{b:g}"}} {running}')
        out.append(f'{self.name}_bucket{{le="+Inf"}} {self.n}')
        out += [f"{self.name}_sum {self.total:g}", f"{self.name}_count {self.n}"]
        return out


def _labels(key: tuple) -> str:
    return "{" + ",".join(f'{k}="{v}"' for k, v in key) + "}" if key else ""


def render() -> str:
    with _lock:
        lines = [line for m in _all for line in m.render()]
    return "\n".join(lines) + "\n"


TURNS = Counter("hello60_turns_total", "Agent turns, by stage before the turn and how the input was read")
STAGE_REACHED = Counter("hello60_stage_reached_total", "Times a conversation entered a stage (drop-off funnel)")
TOOL_CALLS = Counter("hello60_tool_calls_total", "Agent tool calls, by tool")
POLICY = Counter("hello60_policy_events_total", "Policy gate outcomes, by check and result")
LLM_CALLS = Counter("hello60_llm_calls_total", "Model calls, by prompt and outcome (ok, no_call, breaker_open, "
                    "budget_spent, all_failed)")
STALE = Counter("hello60_stale_actions_total", "Taps on buttons from an earlier turn, answered with the current ones")
REPLAYS = Counter("hello60_turn_replays_total", "Repeated turns (double taps, retries) answered from the first reply")
MEMORY_CALLS = Counter("hello60_memory_calls_total", "Memory service calls, by operation and result (ok, miss, "
                       "locked, down)")
MEMORY_MS = Histogram("hello60_memory_ms", "Time for one memory service call, in milliseconds",
                      (5, 10, 25, 50, 100, 250, 500, 1000, 2500))
BOOKINGS = Counter("hello60_bookings_total", "Meetings booked and email-only requests, by kind")
ERRORS = Counter("hello60_turn_errors_total", "Turns that hit an unexpected error and got a safe reply")
TURN_MS = Histogram("hello60_turn_ms", "Time to answer one agent turn, in milliseconds",
                    (25, 50, 100, 250, 500, 1000, 2500, 5000, 10000))
STATEMENTS = Counter("hello60_statements_total", "CAS statements uploaded, by result (read or failed)")
FI_EVALS = Counter("hello60_fi_evals_total", "Future AGI eval runs, by eval and result (passed, failed, error)")
JOB_RUNS = Counter("hello60_job_runs_total", "Background job runs, by job and result (ok, failed, skipped: another server holds the lock)")


def quantile(h: Histogram, q: float) -> float | None:
    """Upper bound of the bucket holding the q-th observation (an estimate, as Prometheus does)."""
    with _lock:
        if not h.n:
            return None
        target, running = q * h.n, 0
        for b, c in zip(h.buckets, h.counts, strict=False):
            running += c
            if running >= target:
                return b
    return float("inf")


def total(c: Counter, **match: str) -> float:
    """Sum of a counter over every label set that includes these labels."""
    want = {(k, str(v)) for k, v in match.items()}
    with _lock:
        return sum(v for key, v in c.values.items() if want <= set(key))
