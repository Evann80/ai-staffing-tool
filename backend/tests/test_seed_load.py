"""The dataset loads into Postgres. Uses its own database, so the app's data is untouched.

Skipped when Postgres is not running: start it with `docker compose up -d`.
"""

from collections.abc import Iterator
from dataclasses import fields
from datetime import date

import psycopg
import pytest
from psycopg import sql

from app.config import database_url
from app.seed.generate import generate
from app.seed.load import reset_and_load
from app.seed.rows import Dataset

TEST_DATABASE = "staffing_test"


@pytest.fixture(scope="module")
def data() -> Dataset:
    """Generate the dataset once for the whole module.

    Returns:
        The dataset for seed 42 as of 11 December 2026.
    """
    return generate(seed=42, today=date(2026, 12, 11))


@pytest.fixture(scope="module")
def conn(data: Dataset) -> Iterator[psycopg.Connection]:
    """Load the dataset into the test database and give a connection to it.

    The tests of the module are skipped when Postgres cannot be reached.

    Args:
        data: The dataset to load.

    Yields:
        An open connection to the `staffing_test` database.
    """
    try:
        create_test_database(database_url())
    except (RuntimeError, psycopg.OperationalError):
        pytest.skip("Postgres is not reachable")
    with psycopg.connect(database_url(), dbname=TEST_DATABASE) as connection:
        reset_and_load(connection, data)
        yield connection


def create_test_database(url: str) -> None:
    """Create the `staffing_test` database if it does not exist yet.

    Args:
        url: Connection URL of the application database, on the same server.
    """
    # CREATE DATABASE cannot run inside a transaction, hence autocommit.
    with psycopg.connect(url, autocommit=True, connect_timeout=3) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [TEST_DATABASE])
        if not exists.fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DATABASE)))


def test_every_row_is_loaded(conn: psycopg.Connection, data: Dataset) -> None:
    for table in fields(data):
        count = conn.execute(
            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table.name))
        ).fetchone()[0]
        assert count == len(getattr(data, table.name)), table.name


def test_loading_twice_gives_the_same_database(conn: psycopg.Connection, data: Dataset) -> None:
    reset_and_load(conn, data)
    assert conn.execute("SELECT count(*) FROM people").fetchone()[0] == len(data.people)


def test_new_rows_get_fresh_ids(conn: psycopg.Connection, data: Dataset) -> None:
    new_id = conn.execute(
        "INSERT INTO skills (name, category, description) "
        "VALUES ('Test skill', 'modelling', 'Added by a test.') RETURNING skill_id"
    ).fetchone()[0]
    conn.rollback()
    assert new_id == len(data.skills) + 1


def test_nobody_is_booked_beyond_their_capacity(conn: psycopg.Connection) -> None:
    """Same rule as in test_seed.py, checked with the calendar join the app will use."""
    overbooked = conn.execute(
        """
        SELECT a.person_id, c.day, sum(a.fte) AS load
        FROM assignments a
        JOIN calendar c ON c.day BETWEEN a.start_date AND a.end_date
        JOIN people p ON p.person_id = a.person_id
        WHERE a.status = 'confirmed'
        GROUP BY a.person_id, c.day, p.capacity_fte
        HAVING sum(a.fte) > p.capacity_fte
        LIMIT 5
        """
    ).fetchall()
    assert overbooked == []
