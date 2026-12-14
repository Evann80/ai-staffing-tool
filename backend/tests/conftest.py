"""Small integration fixture. Always connect to the disposable test database."""

from collections.abc import Iterator
from datetime import date
from unittest.mock import AsyncMock

import httpx2
import psycopg
import pytest
from psycopg import sql

from app.config import database_url
from app.seed.generate import generate
from app.seed.load import reset_and_load


@pytest.fixture(autouse=True)
def offline_models(monkeypatch: pytest.MonkeyPatch):
    """Keep local model configuration and secrets out of the tests.

    Args:
        monkeypatch: Removes model settings for the duration of each test.
    """
    for key in (
        "MISTRAL_INTAKE_MODEL",
        "MISTRAL_RECOMMEND_MODEL",
        "MISTRAL_PLAN_MODEL",
        "MISTRAL_CONCESSION_MODEL",
        "MISTRAL_LEADERSHIP_MODEL",
        "MISTRAL_EXPLORE_MODEL",
        "MISTRAL_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def mistral(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Stand in for Mistral's network while the SDK stays real.

    Queue replies on the mock with `side_effect`, then read the requests it received.
    Ask for it after `conn` or `database`, which both clear the API key.

    Args:
        monkeypatch: Sets a placeholder key and replaces the HTTP transport.

    Returns:
        The mock that receives every request the SDK sends.
    """
    monkeypatch.setenv("MISTRAL_API_KEY", "offline")
    mock = AsyncMock()
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", mock)
    return mock


@pytest.fixture(scope="session")
def test_url() -> str:
    """Create the disposable database if needed and reset its tables once per run.

    Skip database tests if Postgres is unreachable or no connection is configured.

    Returns:
        The connection string targeting the seeded staffing_test database.
    """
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
    """Isolate service tests from each other and keep model calls offline.

    Args:
        test_url: Connection string for the seeded test database.
        monkeypatch: Redirects application connections and clears the model key.

    Yields:
        A connection whose enclosing transaction rolls back after the test.
    """
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    with psycopg.connect(test_url) as db, db.transaction(force_rollback=True):
        yield db


@pytest.fixture
def database(test_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[psycopg.Connection]:
    """Allow real commits between HTTP calls and restore the seed after the test.

    Args:
        test_url: Connection string for the disposable database.
        monkeypatch: Redirects the API to that database and disables live model calls.

    Yields:
        An autocommit connection for checking the effects of completed API calls.
    """
    monkeypatch.setenv("DATABASE_URL", test_url)
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    with psycopg.connect(test_url, autocommit=True) as db:
        try:
            yield db
        finally:
            reset_and_load(db, generate(42, date(2026, 12, 11)))
