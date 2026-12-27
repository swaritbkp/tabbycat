import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def _clean_database():
    """With DATABASE_URL set, the whole suite runs against Postgres; start from empty tables."""
    if os.getenv("DATABASE_URL"):
        import psycopg
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            c.execute("truncate sessions, consent_log cascade")
    yield
