import os

import pytest

os.environ.setdefault("HELLO60_STRICT", "1")     # a bug in the agent's own copy raises in tests


@pytest.fixture(scope="session", autouse=True)
def _clean_database():
    """With DATABASE_URL set, the whole suite runs against Postgres; start from empty tables."""
    if os.getenv("DATABASE_URL"):
        import psycopg
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            c.execute("truncate sessions, consent_log cascade")
    yield


@pytest.fixture(autouse=True)
def _fresh_limits():
    """Each test starts with empty rate counters, so the suite never trips its own limits."""
    from hello60.limits import LIMITER
    LIMITER.reset()
    yield
