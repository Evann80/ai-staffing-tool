"""Write the API contract to `backend/openapi.json`.

    uv run python -m app.api.export_openapi

The file is committed, so a change of contract shows up in the diff of a pull request.
A test fails when it is out of date.
"""

import json
from pathlib import Path

from app.api.main import app

OPENAPI_FILE = Path(__file__).resolve().parents[2] / "openapi.json"


def contract_as_json() -> str:
    """Render the OpenAPI description of the application.

    Returns:
        The contract as indented JSON, ending with a line break.
    """
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OPENAPI_FILE.write_text(contract_as_json())
    print(f"Wrote {OPENAPI_FILE}")
