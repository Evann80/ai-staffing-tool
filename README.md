# Staffstral

Staffstral helps an AI services team staff customer work. An account lead describes a need, a staffing manager compares feasible teams and leadership tracks the impact of confirmed bookings. All customers, people, biographies and contracts are fictional.

## Run locally

You need Docker with Compose, [uv](https://docs.astral.sh/uv/), Node.js 22.12+ and [pnpm](https://pnpm.io/) 12.26.0. From a fresh checkout, start Postgres 17 on port 54329 and load the example dataset.

**Use a disposable local database.** The seed command drops and recreates the application tables in `DATABASE_URL`. Run it once for setup or to reset the demo. Normal restarts preserve your changes.

```bash
cp .env.example .env
docker compose up -d --wait
cd backend
uv sync --locked
uv run --locked python -m app.seed --today 2026-12-11
```

For language features, put a Mistral API key in `MISTRAL_API_KEY` in the root `.env` before starting the API. Only the server reads it. Analysis, free-text plan changes and automatic profile comparisons send the relevant fictional data to Mistral and may incur costs. Without a key, enter the lines and changes manually. The manager still gets calculated teams automatically. The same matching, approval and reporting rules apply.

Start each process in a separate terminal from the repository root.

```bash
cd backend
uv run --locked uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1 --port 5173 --strictPort
```

Open [Staffstral](http://127.0.0.1:5173/requests) or the [interactive API](http://127.0.0.1:8000/docs). The local role switcher sets the `X-User-Id` header. The API checks roles and customer ownership. Anyone can switch identities in this demo, so keep it local.

## Try a staffing request

The default seed (42) at the date above gives 421 people across five regions, 42 customers, 89 contracts and 104 existing requests. The following request is created during the walkthrough.

1. As **Claire**, open **New request**. Choose **Orvane Energy** and the **Load forecasting pilot** contract. Use **Try an example** to fill in the message below. Choose **Draft with Mistral** or enter the two needs manually.

   > Two full-time people in France for time series analysis from March 1 to April 30, plus one person part time in France for scoping before delivery.

2. Review the extracted lines. Use **Forecasting** for delivery and **Use-case discovery** for scoping, both at **advanced** level (2 of 3). Keep both in France. Submit the incomplete request. As **Sofia**, find it under requests needing information and ask Claire for the missing details. As **Claire**, set scoping to 0.4 FTE from 1 to 26 February 2027 and send the answer.
3. As **Marc**, set **As of** to 15 February 2027 to see March demand. France has two more open FTE than before submission. The value month is an independent control.
4. As **Sofia**, open the request. Delivery options appear automatically. With a successful model call, **Mistral’s pick** appears first. Compare coverage and handovers, inspect a profile and check any cited excerpts. Propose **Coverage and continuity** for delivery. Scoping options refresh to account for the proposed team. Propose a full-coverage option for scoping. Confirm the team. Check the same report as Marc. France's gap has fallen by two FTE.
5. As **Claire**, choose **Change plan** on the same request. Review the new delivery dates (15 March to 14 May) and the contract warning, then confirm the change.

   > Please push the delivery back by two weeks, keeping the duration and leaving scoping unchanged.

6. As **Sofia**, check Karim's leave from 12 to 23 April. Choose **Suggest a fix**, review the replacement, propose it and confirm. Check the activity history, coverage and unchanged scoping dates. The contract still ends on 30 April.

For a separate case, choose **Pre-sales** and ask for one expert in France for a one-hour workshop on retrieval-augmented generation on 19 January 2027. The workload is 0.125 FTE for one day. It contributes to pre-sales figures separately from contract staffing.

## How decisions work

- **Intake.** Mistral Chat Completions returns typed drafts. Python checks catalog IDs, source excerpts and required fields. Relative plan changes are computed from stored dates. The user reviews a field-level diff before applying a change.
- **Automatic suggestions.** Submission or a clarification answer starts matching once every line is complete. Applying a change or proposing a team refreshes the remaining unstaffed lines because the request version and availability can change. Each pass makes at most one Mistral call per line with feasible teams, shared across managers. The original remote policy applies. Opening the workspace never calls Mistral.
- **Matching.** Parameterised SQL finds skills and existing commitments. Python scores eligible people on skill levels (50 points), available capacity (40) and region (10). It builds up to three distinct teams day by day, allows partial seats and merges consecutive allocations. This is a per-line heuristic. It does not optimise across every request or minimise handovers globally.
- **Experience.** Mistral sees the brief and short biographies for the feasible teams. It can select an existing option and supply exact excerpts. The server verifies the option, membership and quotations. The manager judges relevance. There is no embedding index. The model cannot discover people outside these options. The example configuration uses `mistral-small-2603` for responsiveness. Set `MISTRAL_RECOMMEND_MODEL=mistral-large-4-0` to try the larger model.
- **Approval.** Proposals capture the request version. A manager can approve partial coverage. Request status and covered FTE-days are independent. Previous bookings remain in force until confirmation locks the proposed people and checks conflicts again. Events record who applied each change.
- **Reporting.** SQL views calculate staffed people, prorated contract value per staffed FTE and next month's unmet demand. Reports use weekdays and confirmed bookings. Scheduling also accounts for national holidays and individual leave. Selecting a date evaluates the current plan for that day. It does not reconstruct past versions of the plan.

## How suggestions reach the workspace

The API saves a pending preview for each manager in the same transaction as the request event. FastAPI `BackgroundTasks` then runs [the matching and recommendation step](backend/app/suggestions.py) one line at a time after the response. A slow or invalid Mistral reply leaves the calculated teams available. The workspace reads `GET /lines/{line_id}/options` while generation is in progress. A new request event makes old previews unusable.

If matching fails, the manager can retry immediately with **Generate options**. If the server stops before it can record the failure, the preview expires one minute after scheduling. Reopening the workspace does not restart this timer.

Another request can book someone without changing the current request. When a manager opens a saved team or proposes it, the server recomputes the options locally and compares the people, dates and FTE by option key. A change hides the old choices and prompts a fresh search. Final confirmation still checks conflicts under lock.

## Verification

With Postgres running, use the following commands from the repository root. Tests recreate the separate `staffing_test` database tables and make no live model calls. Database tests are skipped if Postgres is unreachable.

```bash
(cd backend && uv run --locked ruff check . && uv run --locked pytest -q)
(cd frontend && pnpm typecheck && pnpm lint && pnpm test && pnpm build)
```

Start with [the cross-role integration tests](backend/tests/test_api_contract.py), [matching examples](backend/tests/test_matching.py), [model validation tests](backend/tests/test_ai.py) and [hand-calculated metrics](backend/tests/test_reporting.py). After changing the API contract, regenerate the OpenAPI snapshot and frontend types.

```bash
cd backend
uv run --locked python -m app.api.export_openapi
uv run --locked python -m app.api.export_types
```
