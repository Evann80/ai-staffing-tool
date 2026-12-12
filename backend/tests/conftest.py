"""Small integration fixture. Always connect to the disposable test database."""

from collections.abc import Iterator
from datetime import date

import psycopg
import pytest
from psycopg import sql

from app.config import database_url
from app.seed.generate import generate
from app.seed.load import reset_and_load


@pytest.fixture(autouse=True)
def offline_models(monkeypatch: pytest.MonkeyPatch):
    """Keep local model configuration and secrets out of the tests."""
    for key in ("MISTRAL_RECOMMEND_MODEL", "MISTRAL_SMALL_MODEL", "MISTRAL_API_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture(scope="session")
def test_url() -> str:
    """Create the test database when required and seed it once per run."""
    name = "staffing_test"
    try:
        url = database_url()
        admin = psycopg.connect(url, autocommit=True, connect_timeout=3)
    except (RuntimeError, psycopg.OperationalError):
        pytest.skip("Postgres is not reachable")
    with admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    dsn = psycopg.conninfo.make_conninfo(url, dbname=name)
    with psycopg.connect(dsn) as db:
        reset_and_load(db, generate(42, date(2026, 12, 11)))
    return dsn


@pytest.fixture
def conn(test_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[psycopg.Connection]:
    """Roll back each service test and keep any model calls offline."""
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    with psycopg.connect(test_url) as db, db.transaction(force_rollback=True):
        yield db
