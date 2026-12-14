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

| Task | Default model | Environment variable |
| --- | --- | --- |
| Request analysis | `mistral-medium-2604` | `MISTRAL_INTAKE_MODEL` |
| Free-text plan changes | `mistral-medium-2604` | `MISTRAL_PLAN_MODEL` |
| Profile comparisons | `mistral-small-2603` | `MISTRAL_RECOMMEND_MODEL` |

Use versioned model IDs for each override.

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

1. As **Claire**, open **New request** and choose **Try an example**. Check **Orvane Energy** and the **Load forecasting pilot** contract. Choose **Draft with Mistral** or **Enter manually**.

   > Two full-time people in France for time series analysis from March 1 to April 30, plus one person part time in France for scoping before delivery.

2. Review the two needs in France. Use **Forecasting** for two full-time people from 1 March to 30 April 2027 and **Use-case discovery** for one person on scoping. Compare each quoted phrase with the suggested level. Set both skills to **Advanced**. Leave the scoping dates and FTE blank. Choose **Submit request**. The request appears in the staffing queue automatically. Both roles see the saved levels.
3. Use the **DEMO** header for all role changes. Select **Sofia · Staffing Manager** to preview teams on the same request. In **Discussion**, choose **Ask a question**, check the missing details and select **Send question**. Switch to **Claire** in the header, then choose **Update details**. Set scoping to 0.4 FTE from 1 to 26 February 2027, add a note and **Save and send reply**.
4. Switch to **Marc**. Set **As of** to 15 February 2027 and look at March demand in France. The value month is independent. Select **Sofia** in the header to reopen the same request.
5. Compare coverage and handovers in **Team options**. Teams A and C cover the same work with the same people. Inès Marchetti starts on 12 April in A and 22 March in C. A successful recommendation puts **Mistral’s pick** first. To start from a person, choose **Browse people**, search for Karim Haddad and check his fit. Choose **Review team A**, then **Add team A to proposal**.
6. Scoping opens next. Choose **Search people**, search for Thomas Guérin and select **Check fit**. **Add Thomas Guérin to proposal** opens **Review & confirm**. Check all 96 FTE-days and choose **Confirm staffing**. Switch to Marc again. The reporting dates stay selected and France’s gap has fallen by two FTE.
7. Select **Claire** in the header to return to the request. Choose **Change plan**, enter the message below and select **Review changes**. Check both new delivery dates (15 March to 14 May) against the contract end date (30 April). **Discard draft** leaves the plan untouched. Choose **Confirm change** to send it for review. Existing bookings stay in force and Claire cannot edit the plan again until staffing confirms it.

   > Please push the delivery back by two weeks, keeping the duration and leaving scoping unchanged.

8. Switch to **Sofia** in the header. Check the contract notice and Karim’s leave from 12 to 23 April. Review the suggested cover by Inès, choose **Add fix to proposal** and then **Confirm staffing**. Check the activity history, coverage and unchanged scoping dates. The notice stays visible for work outside the contract, including February scoping. The contract still ends on 30 April.

**Review a partial proposal.** After step 5, **Review proposal** shows what would remain open by need and date. **Choose person** returns to scoping. **Confirm partial staffing** books only the proposed work. Use **Open seats** to find confirmed requests with gaps.

**Change a choice.** Checking a fit leaves bookings and proposals untouched. For a single seat, a qualified person available for the full period can replace the proposal for that need. Use **Change person** and **Replace with** followed by the name. For multiple seats, partial coverage and handovers, choose a team. Existing bookings stay in place until confirmation. The server rechecks availability at proposal and confirmation.

For a separate case, choose **Pre-sales** and ask for one expert in France for a one-hour workshop on retrieval-augmented generation on 19 January 2027. The workload is 0.125 FTE for one day. It contributes to pre-sales figures separately from contract staffing.

## Try the same request in another language

Use the Orvane contract above. Paste this into **New request** and choose **Draft with Mistral**.

> Il nous faut deux personnes francophones en France pour la prévision de la demande, chacune trois jours par semaine pendant deux semaines à partir du 1er mars.

Check for two people at **0.6 FTE each** in France, with **Forecasting** and **French**, from 1 to 12 March 2027. Once submitted and ready for staffing, try **Change plan** in a different language.

> Retrasa el proyecto dos semanas sin cambiar la duración.

Review the new dates, 15 to 26 March. Staffstral accepts multilingual briefs and changes. The model writes project titles, line labels and recommendation rationales in English so that colleagues can review the same plan. The interface, catalog, clarification prompts and warnings also use English. Original messages, user edits and verbatim excerpts retain their language.

### How multilingual input works

- Each action uses one structured Mistral call. The model interprets the original text directly, including mixed languages, and maps phrases to [typed fields](backend/app/ai/intents.py) and catalog IDs. A translation step would add latency and make it harder to trace each field back to the original message.
- The backend checks that evidence belongs to the source, restricts IDs to the supplied catalog or request and checks numeric consistency. For skills, the model cites both the term and its surrounding clause. If the model changes an inflection, the reviewer sees the longer verbatim excerpt from the same phase. Each date has its own citation and an optional year. [Calendar rules](backend/app/request_dates.py) resolve missing years, including ranges across New Year. Python computes allocations and shifts from the stated units. Unquantified part time stays open.
- An exact quote proves where the text came from. Its meaning still depends on the model, especially for numbers in words and implicit headcounts. Review the draft before submission. An unsupported date stays empty at intake and blocks an attempted date edit.

## How decisions work

- **Intake.** Mistral Chat Completions returns typed drafts. Python checks catalog IDs, source excerpts and required fields. Relative plan changes are computed from stored dates. The user reviews a field-level diff before applying a change.
- **Automatic suggestions.** Submission and edits to request fields start matching for each complete line. While the request needs clarification, managers can inspect teams and coverage. The server blocks proposals and confirmation until the request is ready. Questions and text-only replies invalidate previews without restarting matching. Applying a change or proposing a team refreshes the remaining unstaffed lines because the request version and availability can change. Each pass makes at most one Mistral call per line with feasible teams, shared across managers. The original remote policy applies. Opening the workspace never calls Mistral.
- **Matching.** Parameterised SQL finds skills and existing commitments. Python scores eligible people on skill levels (50 points), available capacity (40) and region (10). It builds up to three distinct teams day by day, allows partial seats and merges consecutive allocations. This is a per-line heuristic. It does not optimise across every request or minimise handovers globally.
- **Experience.** Mistral sees the brief and short biographies for the feasible teams. It can select an existing option and supply exact excerpts. The server verifies the option, membership and quotations. The manager judges relevance. There is no embedding index. The model cannot discover people outside these options. Set `MISTRAL_RECOMMEND_MODEL=mistral-large-4-0` to try the larger model.
- **Approval.** Proposals capture the request version. A manager can approve partial coverage. Request status and covered FTE-days are independent. Editing only unstaffed lines keeps the request confirmed and listed under **Open seats**. Editing a booked line sends the revised team back for review. Previous bookings remain in force until confirmation locks the proposed people and checks conflicts again. Events record who applied each change.
- **Reporting.** SQL views calculate staffed people, prorated contract value per staffed FTE and next month's unmet demand. Reports use weekdays and confirmed bookings. Scheduling also accounts for national holidays and individual leave. Selecting a date evaluates the current plan for that day. It does not reconstruct past versions of the plan.

## How suggestions reach the workspace

The API saves a pending preview for each manager in the same transaction as the request event. FastAPI `BackgroundTasks` then runs [the matching and recommendation step](backend/app/suggestions.py) one line at a time after the response. A slow or invalid Mistral reply leaves the calculated teams available. The workspace reads `GET /lines/{line_id}/options` while generation is in progress. A new request event makes old previews unusable.

On a ready request, use **Find teams** if there is no saved preview or **Retry search** after a failure. **Compare with Mistral** checks the experience of people in those teams. The selected schedule remains visible during the comparison. If the server stops before it can record the failure, the preview expires one minute after scheduling. Reopening the workspace does not restart this timer.

Another request can book someone without changing the current request. When a manager opens a saved team or proposes it, the server recomputes the options locally and compares the people, dates and FTE by option key. A change hides the old choices and prompts a fresh search. Final confirmation still checks conflicts under lock.

When a revised plan creates conflicts, the same background task mechanism prepares a replacement for the first gap before any team recommendations. [The replacement search](backend/app/planning.py) runs once for all managers using skills, daily capacity and continuity, without a model call. Each manager can dismiss their own copy. Opening the request reads `GET /requests/{request_id}/conflict-fix`. Both reading and proposing recheck the conflict and the selected person's availability. **Retry search** runs a fresh search after failure, a lack of cover or a stale result. Proposing one fix prepares the next outstanding conflict. Only **Confirm staffing** changes bookings.

## Verification

With Postgres running, use the following commands from the repository root. Tests recreate the separate `staffing_test` database tables and make no live model calls. Database tests are skipped if Postgres is unreachable.

```bash
(cd backend && uv run --locked ruff check . && uv run --locked pytest -q)
(cd frontend && pnpm typecheck && pnpm lint && pnpm test && pnpm build)
```

The optional live checks use the seeded demo database and a configured key. They record audit metadata without creating staffing requests. Running both files makes **20 billable calls**.

- [Orvane](backend/evals/orvane.py) covers three briefs and three plan changes. Check that Advanced maps to level 2, and that moving delivery preserves its duration and leaves scoping unchanged.
- [Multilingual](backend/evals/multilingual.py) covers one intake and one recommendation with French profile excerpts in each of seven input languages (English, French, Japanese, Arabic, Spanish, Brazilian Portuguese and Simplified Chinese).

The tests compare staffing facts and check that citations appear verbatim in the source. The optional `eval` group includes Lingua to check the language of each generated title, line label and rationale independently. Use `-s` to inspect the text, especially short phrases that are hard to classify. The application uses prompt and schema instructions for English output. Language detection runs only in the evaluation suite.

```bash
(cd backend && uv run --locked --group eval pytest -v -s evals/orvane.py evals/multilingual.py)
```

Start with [the cross-role integration tests](backend/tests/test_api_contract.py), [matching examples](backend/tests/test_matching.py), [model validation tests](backend/tests/test_ai.py) and [hand-calculated metrics](backend/tests/test_reporting.py). After changing the API contract, regenerate the OpenAPI snapshot and frontend types.

```bash
cd backend
uv run --locked python -m app.api.export_openapi
uv run --locked python -m app.api.export_types
```
