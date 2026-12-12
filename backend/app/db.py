"""Database access: one function that opens a connection."""

import psycopg

from app.config import database_url


def connect(url: str | None = None) -> psycopg.Connection:
    """Open a connection to Postgres.

    Args:
        url: Connection URL. Defaults to the application database (`DATABASE_URL`).

    Returns:
        An open connection. Used in a `with` block, it commits at the end, rolls
        back if an error is raised, then closes.

    Raises:
        RuntimeError: If neither a URL nor DATABASE_URL is available.
        psycopg.OperationalError: If the connection to Postgres fails.
    """
    return psycopg.connect(url or database_url())
