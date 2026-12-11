"""Reset the database and fill it with fictional data.

uv run python -m app.seed                      # data as of today
uv run python -m app.seed --today 2026-12-17   # data as of another day
"""

import argparse
from dataclasses import fields
from datetime import date

from app.db import connect
from app.seed.generate import generate
from app.seed.load import reset_and_load


def main() -> None:
    """Read the command line, generate the dataset and load it into the database.

    Options: `--today` is the day the data is built for (default: the current
    date) and `--seed` picks the dataset (default: 42). Prints the number of rows
    loaded in each table.
    """
    parser = argparse.ArgumentParser(description="Reset the database with fictional data.")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today())
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    data = generate(seed=args.seed, today=args.today)
    with connect() as conn:
        reset_and_load(conn, data)

    print(f"Database reset with data as of {args.today} (seed {args.seed}).")
    for table in fields(data):
        print(f"  {table.name:<18} {len(getattr(data, table.name)):>6}")


if __name__ == "__main__":
    main()
