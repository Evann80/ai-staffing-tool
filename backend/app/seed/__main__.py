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

    By default the application follows the current date. Pass --today to pin
    a reproducible demo and --seed to select a dataset (default 42).
    """
    parser = argparse.ArgumentParser(description="Reset the database with fictional data.")
    parser.add_argument(
        "--today", type=date.fromisoformat, help="Pin the application date (YYYY-MM-DD)."
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    reference = args.today or date.today()
    data = generate(seed=args.seed, today=reference)
    if args.today is None:
        # Keep the generated rows but let the application clock advance each day.
        data.demo_clock.clear()
    with connect() as conn:
        reset_and_load(conn, data)

    clock = "fixed date" if args.today else "live date"
    print(f"Database reset with data as of {reference} (seed {args.seed}, {clock}).")
    for table in fields(data):
        print(f"  {table.name:<18} {len(getattr(data, table.name)):>6}")


if __name__ == "__main__":
    main()
