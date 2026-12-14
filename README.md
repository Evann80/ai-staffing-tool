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
| Advice on a need nobody can staff | `mistral-medium-2604` | `MISTRAL_CONCESSION_MODEL` |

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

1. As **Claire**, open **New request**. Choose **Orvane Energy** and the **Load forecasting pilot** contract. Use **Try an example** to fill in the message below. Choose **Draft with Mistral** or enter the two needs manually.

   > Two full-time people in France for time series analysis from March 1 to April 30, plus one person part time in France for scoping before delivery.

2. Review the extracted lines. Use **Forecasting** for delivery and **Use-case discovery** for scoping, both at **advanced** level (2 of 3). Keep both in France. Submit the incomplete request. As **Sofia**, find it under **Needs info**. Compare delivery teams in **Team preview**. Scoping has no preview yet. Use **Ask account lead** to request the missing details. As **Claire**, set scoping to 0.4 FTE from 1 to 26 February 2027 and send the answer.
3. As **Marc**, set **As of** to 15 February 2027 to see March demand. France has two more open FTE than before submission. The value month is an independent control.
4. As **Sofia**, open the request. Delivery options appear automatically. With a successful model call, **Mistral’s pick** appears first. Compare coverage and handovers, inspect a profile and check any cited excerpts. Propose **Coverage and continuity** for delivery. Scoping options refresh to account for the proposed team. Propose a full-coverage option for scoping. Confirm the team. Check the same report as Marc. France's gap has fallen by two FTE.
5. As **Claire**, choose **Change plan** on the same request. Review the new delivery dates (15 March to 14 May) and the contract warning, then confirm the change.

   > Please push the delivery back by two weeks, keeping the duration and leaving scoping unchanged.

6. As **Sofia**, check Karim's leave from 12 to 23 April. Review the suggested cover by Inès, choose **Propose this fix** and then **Confirm staffing**. Check the activity history, coverage and unchanged scoping dates. The contract still ends on 30 April.

To see a need nobody can staff, create a second request as **Claire** for **Orvane Energy**: one full-time person in France from 1 to 26 March 2027, with **Cloud infrastructure** at **expert** level and **Security and compliance** at **advanced** level. As **Sofia**, open it. No team fits, so the workspace shows the computed alternatives with Mistral's advice: lower Cloud infrastructure to advanced, or share the seat between two half-time roles. Send one to Claire. As **Claire**, open the request from **Decide →**, then accept it or decline it with a reason. After a decline, Sofia reads the reason and Mistral no longer recommends that alternative. After an acceptance, Sofia staffs the changed need as usual. Bookings made earlier can change who is available, and with it the alternatives.

On the scoping line, open **Find a person** and type a name. Checking skills and availability leaves the request unchanged. A qualified person can cover a single-seat line for the full period, even after a team option has been proposed. **Propose replacement** updates the proposal for that line only. Existing bookings stay in place until **Confirm staffing**. The server rechecks availability at both steps. Use team options for multiple seats, partial coverage and handovers.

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
- An exact quote shows where the text came from. Python checks numeric literals and computes dates and rates. The model interprets words, units, shift direction and which lines to change. Check those choices in the draft or in the before-and-after view. No proposal changes the plan until someone accepts it.
- [Shared instructions and examples](backend/app/ai/draft_prompts.py) distinguish a rate, a wait until the start and the length of the work. For a fraction in words or digits, Mistral extracts both numbers and the words for the time commitment. Python checks the evidence and divides. “Three eighths of her time” and “3/8 FTE” both give 0.375 FTE per person. A date like “1/5” alone supplies no allocation.

### How dates are calculated

Mistral extracts the original count and unit. Python calculates inclusive dates. For two calendar months starting on March 1, the last day is April 30. Starting on March 8 gives May 7. If the next month has no matching day, a one-month request starting on January 31 runs through the last day of February. Month ends can fall on weekends. For a staffing request expressed in whole weeks starting on a Monday, the last day is Friday.

At intake, two explicitly stated dates take precedence over a computed duration. If they disagree, the draft keeps both dates and flags the difference for review. The date warning stays visible until the period is edited. The original message remains available alongside the draft.

“Today”, “tomorrow”, “in three weeks” and “next Monday” use the date shown in the app. A named next weekday means its next occurrence, strictly after that date. Work covering “next week” runs from the following Monday through Friday. A one-hour workshop counts as 0.125 FTE on a single day. If only the week is known, the day needs clarification. Rates use a five-day week and an eight-hour day. Three half days per week give 0.3 FTE, while a single 90-minute workshop gives 0.188 FTE after rounding.

For plan changes, Mistral selects one operation per phase. A shift preserves the elapsed days and can be anchored to either boundary. A fixed deadline keeps the end unchanged. A new range replaces both boundaries. Extending **by** a month adds a month to the stored end. A month-end deadline stays at month end, so April 30 becomes May 31. Setting a **total** of one month computes the inclusive end from the original or revised start.

Scheduling supports whole calendar units. An imprecise day, a fractional month or an unsupported workload needs clarification. An out-of-range allocation leaves the rest of the draft available. A detected inconsistency in an edit blocks the proposal. Review both dates and the affected phase before applying it.

## How decisions work

- **Intake.** Mistral Chat Completions returns typed drafts. Python checks catalog IDs, source excerpts and required fields. Relative plan changes are computed from stored dates. The user reviews a field-level diff before applying a change.
- **Automatic suggestions.** Submission and edits to request fields start matching for each complete line. While the request needs clarification, managers can inspect teams and coverage. The server blocks proposals and confirmation until the request is ready. Questions and text-only replies invalidate previews without restarting matching. Applying a change or proposing a team refreshes the remaining unstaffed lines because the request version and availability can change. Each pass makes at most one Mistral call per line with feasible teams, shared across managers. The original remote policy applies. Opening the workspace never calls Mistral.
- **Matching.** Parameterised SQL finds skills and existing commitments. Python scores eligible people on skill levels (50 points), available capacity (40) and region (10). It builds up to three distinct teams day by day, allows partial seats and merges consecutive allocations. This is a per-line heuristic. It does not optimise across every request or minimise handovers globally.
- **Experience.** Mistral sees the brief and short biographies for the feasible teams. It can select an existing option and supply exact excerpts. The server verifies the option, membership and quotations. The manager judges relevance. There is no embedding index. The model cannot discover people outside these options. Set `MISTRAL_RECOMMEND_MODEL=mistral-large-4-0` to try the larger model.
- **Concessions.** When nobody can contribute to a complete, unstaffed line, Python computes up to three changes to the need that would make it staffable. One kind lowers a mandatory skill by one level: the skill stays mandatory and a level of 1 is never lowered, so an unrecorded skill cannot qualify. The other kind shares a single full-time seat between two half-time roles: every mandatory skill keeps its level and goes to the person of a pair who holds it best, both people must be free at half time on every working day, and the way of sharing that most pairs agree on is kept. These alternatives arrive with the team preview, with Mistral's advice attached. Mistral reads the profiles behind each alternative, picks one or none, quotes the profiles, says what stays unverified and drafts a point to settle with the customer. The server checks the key and every quotation, requires a quotation from each of the two people of a split, and keeps the computed alternatives usable without the model. The staffing manager sends one alternative and the customer's account lead accepts it or declines it with a reason. A declined alternative stays listed but is not recommended again. Acceptance changes the need and reserves nobody: a level is lowered, or the line becomes two half-time lines with the same total volume. The server refuses it if the request changed or the projected people are no longer available. The account lead can restore the original need while nobody is assigned. A pending proposal follows the request version, so any later change to the request withdraws it, including work on another need.
- **Approval.** Proposals capture the request version. A manager can approve partial coverage. Request status and covered FTE-days are independent. Editing only unstaffed lines keeps the request confirmed and listed under **Open seats**. Editing a booked line sends the revised team back for review. Previous bookings remain in force until confirmation locks the proposed people and checks conflicts again. Events record who applied each change.
- **Reporting.** SQL views calculate staffed people, prorated contract value per staffed FTE and next month's unmet demand. Reports use weekdays and confirmed bookings. Scheduling also accounts for national holidays and individual leave. Selecting a date evaluates the current plan for that day. It does not reconstruct past versions of the plan.

## How suggestions reach the workspace

The API saves a pending preview for each manager in the same transaction as the request event. FastAPI `BackgroundTasks` then runs [the matching and recommendation step](backend/app/suggestions.py) one line at a time after the response. A slow or invalid Mistral reply leaves the calculated teams available. The workspace reads `GET /lines/{line_id}/options` while generation is in progress. A new request event makes old previews unusable.

Once the request is ready, the manager can use **Generate options** if matching failed or a text-only reply closed the last question. If the server stops before it can record the failure, the preview expires one minute after scheduling. Reopening the workspace does not restart this timer.

Another request can book someone without changing the current request. When a manager opens a saved team or proposes it, the server recomputes the options locally and compares the people, dates and FTE by option key. A change hides the old choices and prompts a fresh search. Final confirmation still checks conflicts under lock.

When a revised plan creates conflicts, the same background task mechanism prepares a replacement for the first gap before any team recommendations. [The replacement search](backend/app/planning.py) runs once for all managers using skills, daily capacity and continuity, without a model call. Each manager can dismiss their own copy. Opening the request reads `GET /requests/{request_id}/conflict-fix`. Both reading and proposing recheck the conflict and the selected person's availability. **Retry search** runs a fresh search after failure, a lack of cover or a stale result. Proposing one fix prepares the next outstanding conflict. Only **Confirm staffing** changes bookings.

## Verification

With Postgres running, use the following commands from the repository root. Tests recreate the separate `staffing_test` database tables and make no live model calls. Database tests are skipped if Postgres is unreachable.

```bash
(cd backend && uv run --locked ruff check . && uv run --locked pytest -q)
(cd frontend && pnpm typecheck && pnpm lint && pnpm test && pnpm build)
```

The optional live checks use the seeded demo database and a configured key. They record audit metadata without creating staffing requests. Running both files makes **19 billable calls**.

- [Orvane](backend/evals/orvane.py) covers two briefs and three plan changes. Check that moving delivery preserves its duration and leaves scoping unchanged.
- [Multilingual](backend/evals/multilingual.py) covers one intake and one recommendation with French profile excerpts in each of seven input languages (English, French, Japanese, Arabic, Spanish, Brazilian Portuguese and Simplified Chinese).

The tests compare staffing facts and check that citations appear verbatim in the source. The optional `eval` group includes Lingua to check the language of each generated title, line label and rationale independently. Use `-s` to inspect the text, especially short phrases that are hard to classify. The application uses prompt and schema instructions for English output. Language detection runs only in the evaluation suite.

```bash
(cd backend && uv run --locked --group eval pytest -v -s evals/orvane.py evals/multilingual.py)
```

Two opt-in sets exercise the same functions on inputs kept separate from the prompt examples. The allocation set makes **6 additional billable calls** for shares and an ambiguous date. The date set makes **28 additional billable calls** for calendar units, delays, workshops, shift direction, deadlines, ambiguous instructions and mixed edits. Each change is checked against the entire expected diff.

```bash
(cd backend && ORVANE_ALLOCATIONS=1 uv run --locked pytest -v evals/orvane.py -k test_allocation)
(cd backend && ORVANE_DATES=1 uv run --locked pytest -v -s evals/orvane.py -k test_date)
```

Start with [the cross-role integration tests](backend/tests/test_api_contract.py), [matching examples](backend/tests/test_matching.py), [model validation tests](backend/tests/test_ai.py) and [hand-calculated metrics](backend/tests/test_reporting.py). After changing the API contract, regenerate the OpenAPI snapshot and frontend types.

```bash
cd backend
uv run --locked python -m app.api.export_openapi
uv run --locked python -m app.api.export_types
```
