# Staffstral

An AI-native staffing tool built with Mistral. It turns free-text staffing requests into structured needs, matches people on skills, location and dates, and reports staffing KPIs.

All data is fictional.

## Status

Work in progress. What exists today: the database schema, the fictional dataset, the API contract and the shell of the front end. Every route is declared and documented; until a route is implemented, it returns hand-written example data. The screens and the model calls come next.

## Run it locally

Requirements: Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d            # Postgres 17 on localhost:54329
cd backend
uv run python -m app.seed       # reset the database and load the dataset
```

The seed command fills the application database (`staffing`), the one the app reads. It drops every table and loads the data again, so it is also how you get back to the initial state. Two options:

- `--today 2026-12-17` builds the data as of another day (default: the current date). Dates in the dataset are relative to it, so "next month" always has something to show.
- `--seed 7` draws another dataset (default: 42). Same seed and same day give the same rows.

## Run the API

```bash
cd backend
uv run uvicorn app.api.main:app --reload
```

Then open http://localhost:8000/docs to read and try every route. Send the id of a user (1 is the Staffing Manager) in the `X-User-Id` header: the demo has no login, and that header is how the API knows who is calling.

The contract is also committed as `backend/openapi.json`, so a change of contract shows up in the diff of a pull request. After changing a route or a schema, regenerate it:

```bash
uv run python -m app.api.export_openapi
```

## Tests

```bash
cd backend
uv run pytest
uv run ruff check .
```

The tests that load data use a second database on the same server (`staffing_test`), so running them never erases the application's data. They are skipped when Postgres is not running.

## Frontend

Requirements: Node 22.12 or later and [pnpm](https://pnpm.io/).

```bash
cd frontend
pnpm install
pnpm dev                        # http://localhost:5173
pnpm typecheck
pnpm lint
```

The dev server forwards every `/api` call to the API on `localhost:8000`, so the browser sees one origin and the API needs no CORS settings. The front only displays data and calls the API: availability, coverage and KPIs are computed by the backend.

For now the front is a frame: the top bar, the demo switcher between the three roles (Account Lead, Staffing Manager, Leadership) and each role's menu. The switcher is a demo device: permissions belong to the API, not to the front.

## The dataset

It models an AI services team and is built in two layers (`backend/app/seed`).

Generated from a seed (`generate.py`): about 420 people in 5 regions and 11 countries, 35 skills, about 40 customers, about 90 contracts with their staffing requests and confirmed assignments, time off, and the national public holidays of each country. Running contracts are added region by region until about three people in four are staffed, which is the utilisation a services team aims for.

Written by hand on top (`scenarios.py`), so the demo has known answers:

- a rare skill (forecasting) held by nine people, where the best specialist in the customer's region is busy for the first three weeks of the period asked for;
- a one-hour pre-sales workshop;
- a request with missing information;
- a region clearly short of people next month;
- a confirmed staffing where pushing the dates back double-books one of the two people.

Effort has one unit everywhere: a fraction of a full-time person (`fte`) over a date range. One hour on one day is `fte = 0.125`.

## Design choices

**Hand-written SQL, no ORM.** The logic is mostly analytical SQL (availability per day, KPIs as views), which an ORM expresses poorly, so queries are written by hand and parameterised with `psycopg`. The cost is column names repeated in Python; a larger team would add versioned migrations.
