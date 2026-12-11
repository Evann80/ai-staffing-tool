"""Write a generated dataset to Postgres, replacing whatever was there."""

from dataclasses import astuple, fields
from pathlib import Path

import psycopg
from psycopg import sql

from app.seed.rows import Dataset

SCHEMA_SQL = (Path(__file__).resolve().parents[1] / "sql" / "schema.sql").read_text()


def reset_and_load(conn: psycopg.Connection, data: Dataset) -> None:
    """Drop every table, recreate the schema and insert the dataset, in one transaction."""
    with conn.transaction():
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.execute(SCHEMA_SQL)
        # Dataset fields are the table names, in an order that respects foreign keys.
        for table in fields(data):
            insert_rows(conn, table.name, getattr(data, table.name))
        reset_id_sequences(conn)


def insert_rows(conn: psycopg.Connection, table: str, rows: list) -> None:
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
    """Rows were inserted with explicit ids. Move every id sequence past the highest id,
    so the next insert made by the app gets a fresh one."""
    id_columns = conn.execute(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND is_identity = 'YES'"
    ).fetchall()
    for table, column in id_columns:
        conn.execute(
            sql.SQL("SELECT setval(pg_get_serial_sequence({}, {}), max({})) FROM {}").format(
                sql.Literal(table),
                sql.Literal(column),
                sql.Identifier(column),
                sql.Identifier(table),
            )
        )
