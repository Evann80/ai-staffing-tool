"""The FastAPI application.

Run it from `backend/` with `uv run uvicorn app.api.main:app --reload`, then open
http://localhost:8000/docs to read and try the contract.
"""

from fastapi import FastAPI

from app.api.routes import leadership, people, reference, requests, staffing

DESCRIPTION = """
Staffing requests, matching and KPIs for an AI services team. All data is fictional.

- Send the id of the user chosen in "View as" in the `X-User-Id` header.
- Dates are ISO strings and both ends of a period are included.
- `fte` is a fraction of a full-time person, between 0 and 1.
- A route marked "model call" returns a draft. Nothing is written until a person applies it.
- Until a route is implemented, it returns hand-written example data.
"""

app = FastAPI(title="Staffstral API", version="0.1.0", description=DESCRIPTION)

# Everything lives under /api, so the front end and the API can share one origin.
for module in (reference, requests, staffing, people, leadership):
    app.include_router(module.router, prefix="/api")
