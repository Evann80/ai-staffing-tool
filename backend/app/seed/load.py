"""Write a generated dataset to Postgres, replacing whatever was there."""

from dataclasses import astuple, fields
from pathlib import Path

import psycopg
from psycopg import sql

from app.seed.rows import Dataset

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql" / "schema.sql").read_text()


def reset_and_load(conn: psycopg.Connection, data: Dataset) -> None:
    """Replace the content of a database with a dataset, in one transaction.

    Drops every table, recreates them from `schema.sql`, inserts the rows table by
    table, then moves the id sequences. If a step fails, the database is left as
    it was.

    Args:
        conn: Connection to the database to reset.
        data: The rows to insert. Its fields are the table names, in an order that
            respects foreign keys.
    """
    with conn.transaction():
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.execute(SCHEMA_SQL)
        # Dataset fields are the table names, in an order that respects foreign keys.
        for table in fields(data):
            insert_rows(conn, table.name, getattr(data, table.name))
        reset_id_sequences(conn)
        conn.execute(
            """INSERT INTO request_events(request_id, user_id, type, status, summary, created_at)
               SELECT request_id, requested_by, 'submitted', status,
                      'Imported from the initial staffing plan', created_at
               FROM staffing_requests"""
        )


def insert_rows(conn: psycopg.Connection, table: str, rows: list) -> None:
    """Insert the rows of one table in one batch.

    Args:
        conn: Open connection. The caller owns the transaction.
        table: Name of the table.
        rows: Dataclass instances whose fields are named and ordered like the
            columns. An empty list does nothing.
    """
    if not rows:
        return
    columns = [column.name for column in fields(rows[0])]
    insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
        sql.SQL(", ").join(sql.Placeholder() * len(columns)),
    )
    with conn.cursor() as cursor:
        cursor.executemany(insert, [astuple(row) for row in rows])


def reset_id_sequences(conn: psycopg.Connection) -> None:
    """Move every id sequence past the highest id already in its table.

    Rows are inserted with explicit ids, which leaves the sequences at 1. Without
    this step, the first insert made by the application would reuse an id and fail.

    Args:
        conn: Open connection. The caller owns the transaction.
    """
    id_columns = conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND is_identity = 'YES'"
    ).fetchall()
    for table, column in id_columns:
        conn.execute(
            sql.SQL(
                "SELECT setval(pg_get_serial_sequence({}, {}), max({})) FROM {} HAVING count(*) > 0"
            ).format(
                sql.Literal(table),
                sql.Literal(column),
                sql.Identifier(column),
                sql.Identifier(table),
            )
        )
