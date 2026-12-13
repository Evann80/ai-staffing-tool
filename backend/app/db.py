"""Database access: one function that opens a connection."""

import psycopg

from app.config import database_url


def connect(url: str | None = None, *, snapshot: bool = False) -> psycopg.Connection:
    """Open a connection to Postgres.

    Args:
        url: Connection URL. Defaults to the application database (`DATABASE_URL`).
        snapshot: Read all queries from one consistent, read-only snapshot.

    Returns:
        An open connection. Used in a `with` block, it commits at the end, rolls
        back if an error is raised, then closes.

    Raises:
        RuntimeError: If neither a URL nor DATABASE_URL is available.
        psycopg.OperationalError: If the connection to Postgres fails.
    """
    conn = psycopg.connect(url or database_url())
    if snapshot:
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
    return conn
