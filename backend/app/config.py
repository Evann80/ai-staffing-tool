"""Settings read from the environment. Local values live in the .env file at the repository root."""

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def database_url() -> str:
    """Return the connection URL of the application database.

    Returns:
        The value of the `DATABASE_URL` environment variable.

    Raises:
        RuntimeError: If the variable is not set. The message says how to fix it.
    """
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy .env.example to .env at the repository root."
        )
    return url
