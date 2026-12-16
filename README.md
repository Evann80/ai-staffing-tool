# Orchestral

Orchestral helps an AI services team staff customer work. Three roles share the same request:

- **Account lead** (Claire in the demo) describes what the customer needs and any change of plan.
- **Staffing manager** (Sofia) clarifies the need, compares feasible teams and confirms bookings.
- **Leadership** (Marc) follows the impact of confirmed bookings on the KPIs.

All customers, people, biographies and contracts are fictional.

## Principles

**The model understands and explains. The code computes. A person approves.**

- **AI only where it helps.** Mistral reads free text, compares biographies with a project, words questions and answers questions about the figures. Availability, FTE, dates, conflicts, scores and KPIs are computed in Python and SQL, where the result can be tested and repeated.
- **Always a manual path.** Every step of the staffing workflow works without Mistral, whether the key is missing, the call fails or you prefer to do it yourself.
- **A person decides.** Model output is a draft or a suggestion. It never changes a request or books anyone by itself. Selecting a team reserves nobody. Only the staffing manager's confirmation does.
- **Claims can be checked.** Extracted needs show the sentence they come from, and recommendations quote the biographies. The server rejects a quotation that is not in the source text.

| Step | What Mistral adds | Without Mistral | Who approves |
| --- | --- | --- | --- |
| Describe a need | Turns a message into structured needs | **Enter manually** | Account lead submits |
| Clarify | Words the question to ask | Fixed question, or your own text | Staffing manager sends |
| Reply to a question | Finds the changes the reply agrees to, including skill levels | **Update details** | Account lead applies them or sends only the message |
| Choose a team | Recommends one of the computed teams and explains what experience each one brings | Computed teams, or your own team in **Pick manually** | Staffing manager selects, then confirms |
| Change the plan | Turns a sentence into field changes | **Edit manually** | Account lead sends, staffing manager confirms |
| Resolve a conflict | Compares the people who can cover the gap | Computed replacement, or your own choice | Staffing manager applies, then confirms |
| Relax a need nobody can staff | Advises on the computed alternatives | Computed alternatives | Staffing manager sends, account lead accepts |

Two optional assistants answer questions about the KPIs and about staffing trade-offs. They only read data, need a Mistral key, and no step depends on them.

## Staffing 400+ people across regions

Back-and-forth between an account lead and a staffing manager has three causes. Orchestral handles the first two before the manager opens a request, and prepares the third.

- **Missing details.** The account lead sees which fields are missing while writing the request. When the need was drafted with Mistral, the draft also shows the question to answer. Submitting an incomplete request first lists what is missing and recommends completing it, to avoid a round trip with staffing. It can still be sent as is, and is then shown as waiting for them.
- **Finding people.** Python and SQL check skills, leave, holidays and bookings across all regions. Submitting a request prepares up to three teams for each complete need.
- **Trade-offs.** This is the conversation worth keeping. The queue separates requests with a **full team available** from those that **need a trade-off**, so the manager's time goes to the hard ones.

A person still opens and confirms each request. [How the queue is triaged](docs/how-it-works.md#how-the-queue-is-triaged) gives the rule, its limits and measured times.

## Run locally

You need Docker with Compose, [uv](https://docs.astral.sh/uv/), Node.js 22.12+ and [pnpm](https://pnpm.io/) 12.26.0. uv installs Python 3.12+ if it is missing.

**1. Get the code and add your Mistral API key.**

```bash
git clone https://github.com/Evann80/ai-staffing-tool.git
cd ai-staffing-tool
cp .env.example .env
```

Open `.env` and fill in this line **before starting the API**:

```dotenv
MISTRAL_API_KEY=your-key
```

Create a key in the [Mistral console](https://console.mistral.ai) if you do not have one. If you add it later, restart the API. Without a key the app still works through the manual path, but every AI feature is off. `.env` is ignored by Git and only the server reads it.

**2. Start Postgres and load the example data.** Run this from the repository root.

```bash
docker compose up -d --wait
cd backend
uv sync --locked
uv run --locked python -m app.seed --today 2026-12-11
```

The seed creates the tables and loads 421 people, 42 customers, 89 contracts and 104 requests. `--today` sets the date shown in the app. Keep this value to get the figures quoted in the walkthrough below.

**3. Start the API**, still in `backend`.

```bash
uv run --locked uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

**4. Start the interface** in a second terminal, from the repository root.

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1 --port 5173 --strictPort
```

Open [Orchestral](http://127.0.0.1:5173/requests) or the [interactive API](http://127.0.0.1:8000/docs). Switch between Claire, Sofia and Marc at the top of the page. Each switch opens that role's home page. This demo has no login and anyone can switch identity, so keep it local. The API still checks roles and customer ownership on every request.

**Reset the demo.** Run the seed command again from `backend`. It **deletes and recreates** the application tables in `DATABASE_URL`, so point it only at a disposable database. Restarting the API or Postgres keeps your changes. `docker compose down` stops Postgres and keeps the data.

### Models

With a key, these actions send the relevant fictional data to Mistral and may incur costs. Each task has its own setting in `.env`. Restart the API after a change.

| Task | Default model | Environment variable |
| --- | --- | --- |
| Request analysis, clarification questions and account lead replies | `mistral-medium-2604` | `MISTRAL_INTAKE_MODEL` |
| Free-text plan changes | `mistral-medium-2604` | `MISTRAL_PLAN_MODEL` |
| Profile comparisons, including the replacement for a conflict | `mistral-small-2603` | `MISTRAL_RECOMMEND_MODEL` |
| Advice on a need nobody can staff | `mistral-medium-2604` | `MISTRAL_CONCESSION_MODEL` |
| Questions about the KPIs | `mistral-medium-2604` | `MISTRAL_LEADERSHIP_MODEL` |
| Trade-offs on a need that is hard to staff | `mistral-medium-2604` | `MISTRAL_EXPLORE_MODEL` |

Use versioned model IDs for each override. The last two defaults come from live conversations with three models on 14 December 2026, read by hand, and from [an evaluation](backend/evals/assistants.py) that checks the tools called, their arguments and the figures quoted. `mistral-medium-2604` chose the right tools and quoted the figures they returned in every conversation, in about three seconds for a KPI question and four for a trade-off. `mistral-small-2603` was faster but read the wrong day and stated a figure that no tool had returned. `mistral-large-4-0` compares trade-offs in more depth, about one second slower and at twice the length.

## Try a staffing request

This walkthrough follows one request through the three roles. It also works without a key, using the manual path at each step.

1. As **Claire**, open **New request**. Choose **Orvane Energy** and the **Load forecasting pilot** contract. Paste the message below, then choose **Draft with Mistral** or **Enter manually**.

   > Two full-time people in France for time series analysis from March 1 to April 30, plus one person part time in France for scoping before delivery.

2. Review the extracted lines. Use **Forecasting** for delivery and **Use-case discovery** for scoping, both at **advanced** level (2 of 3). Keep both in France. Choose **Submit with missing details**. A dialog names what scoping lacks and suggests completing it first. Choose **Submit as is** to follow the clarification. As **Sofia**, find the request under **Needs info**. Delivery teams can already be compared. Scoping has no preview yet. Use **Ask a question** to request the missing details. As **Claire**, choose **Update details**, set scoping to 0.4 FTE from 1 to 26 February 2027 and save. A notice says that this work starts before the contract.
3. As **Marc**, set **As of** to 15 February 2027 to see March demand. France has two more open FTE than before submission. The value month is an independent control.
4. As **Sofia**, open the request. Delivery options appear automatically. With a successful model call, **Mistral’s pick** appears first. Open each team to compare coverage, handovers and the explanation with its cited excerpts. Choose **Select** on **Coverage and continuity** for delivery. Scoping options refresh to account for that team. Select a full-coverage option for scoping, then choose **Confirm bookings (100%)**. Check the same report as Marc. France's gap has fallen by two FTE.
5. As **Claire**, choose **Change plan** on the same request. Enter the message below and choose **Review changes**, or use **Edit manually**. Check the new delivery dates (15 March to 14 May) and the contract warning, then choose **Send change to staffing**.

   > Please push the delivery back by two weeks, keeping the duration and leaving scoping unchanged.

6. As **Sofia**, check Karim's leave from 12 to 23 April. Review the suggested cover by Inès, choose **Apply suggested fix** and then **Confirm updated bookings**. Check the activity history, coverage and unchanged scoping dates. The contract still ends on 30 April.

To see a need nobody can staff, create a second request as **Claire** for **Orvane Energy**: one full-time person in France from 1 to 26 March 2027, with **Cloud infrastructure** at **expert** level and **Security and compliance** at **advanced** level. As **Sofia**, open it. No team fits, so the workspace shows the computed alternatives with Mistral's advice: lower Cloud infrastructure to advanced, or share the seat between two half-time roles. Send one to Claire. As **Claire**, open the request from **Decide →**, then accept it or decline it with a reason. After a decline, Sofia reads the reason and Mistral no longer recommends that alternative. After an acceptance, Sofia staffs the changed need as usual. Bookings made earlier can change who is available, and with it the alternatives. With a key, **Diagnose & compare trade-offs** also simulates remote work, a date shift and a lower skill level on the same need.

To choose people yourself, open **Pick manually** on a need. Checking someone's skills and availability leaves the request unchanged.

- **One person for the whole period.** On a single-seat need, choose **Select** next to a candidate, or search for a name and choose **Select** or **Replace with** followed by that name.
- **Several people, or partial coverage.** Choose **+ Add to team** on each person. The **Manual team builder** shows the dates each one can take, the coverage and what stays open. **Stage manual team** saves the draft. The button says so when this replaces the current team. Someone below a required skill level, or based in another region while the need is on site, can be added to the preview, but the team cannot be staged with them.
- **People from other regions.** On an on-site need, **Include remote** previews the teams other regions would allow. Choose **Ask … to allow remote** to send the question: the account lead answers, and the teams can then be selected.

Both update the proposal for that need only. Existing bookings stay in place until you confirm, and the server checks availability at both steps. Once a need is fully staffed, the workspace shows the booked team, and **Change team** brings these choices back.

For a separate case, choose **Pre-sales** and ask for one expert in France for a one-hour workshop on retrieval-augmented generation on 19 January 2027. The workload is 0.125 FTE for one day. It contributes to pre-sales figures separately from contract staffing.

## Try the same request in another language

Use the Orvane contract above. Paste this into **New request** and choose **Draft with Mistral**.

> Il nous faut deux personnes francophones en France pour la prévision de la demande, chacune trois jours par semaine pendant deux semaines à partir du 1er mars.

Check for two people at **0.6 FTE each** in France, with **Forecasting** and **French**, from 1 to 12 March 2027. Once submitted and ready for staffing, try **Change plan** in a different language.

> Retrasa el proyecto dos semanas sin cambiar la duración.

Review the new dates, 15 to 26 March. Orchestral accepts multilingual briefs and changes. The model writes project titles, line labels and recommendation rationales in English so that colleagues can review the same plan. The interface, catalog, clarification prompts and warnings also use English. Original messages, user edits and verbatim excerpts retain their language.

## How it works

[docs/how-it-works.md](docs/how-it-works.md) explains the rules behind each step:

- [How decisions work](docs/how-it-works.md#how-decisions-work): matching, recommendations, approvals, assistants and KPIs.
- [How suggestions reach the workspace](docs/how-it-works.md#how-suggestions-reach-the-workspace): background search and checks against stale data.
- [How the queue is triaged](docs/how-it-works.md#how-the-queue-is-triaged): which requests can be booked in full, and what happens with more volume.
- [How multilingual input works](docs/how-it-works.md#how-multilingual-input-works): what the model extracts and how it is checked.
- [How dates are calculated](docs/how-it-works.md#how-dates-are-calculated): calendar and allocation rules.

## Verification

With Postgres running, use the following commands from the repository root. Tests recreate the separate `staffing_test` database tables and make no live model calls. Database tests are skipped if Postgres is unreachable.

```bash
(cd backend && uv run --locked ruff check . && uv run --locked pytest -q)
(cd frontend && pnpm typecheck && pnpm lint && pnpm test && pnpm build)
```

The optional live checks use the seeded demo database and a configured key. They record audit metadata without creating staffing requests. The Orvane and Multilingual files make **19 billable calls** together. The Assistants file adds about 22.

- [Orvane](backend/evals/orvane.py) covers two briefs and three plan changes. Check that moving delivery preserves its duration and leaves scoping unchanged.
- [Assistants](backend/evals/assistants.py) holds ten conversations with the two assistants: two indicators in one question, a follow-up, a French question, the customers behind a regional gap, three questions about individuals, a hard trade-off and a question about another line. It checks the tools called, their arguments and the exact figures quoted, in about **22 billable calls**. Set `MISTRAL_LEADERSHIP_MODEL` and `MISTRAL_EXPLORE_MODEL` to compare models. Run it on its own with `(cd backend && uv run --locked pytest -v -s evals/assistants.py)`.
- [Multilingual](backend/evals/multilingual.py) covers one intake and one recommendation with French profile excerpts in each of seven input languages (English, French, Japanese, Arabic, Spanish, Brazilian Portuguese and Simplified Chinese).

The tests compare staffing facts and check that citations appear verbatim in the source. The optional `eval` group includes Lingua to check the language of each generated title, line label and rationale independently. Use `-s` to inspect the text, especially short phrases that are hard to classify. The application uses prompt and schema instructions for English output. Language detection runs only in the evaluation suite.

```bash
(cd backend && uv run --locked --group eval pytest -v -s evals/orvane.py evals/multilingual.py)
```

Two opt-in sets exercise the same functions on inputs kept separate from the prompt examples. The allocation set makes **6 additional billable calls** for shares and an ambiguous date. The date set makes **30 additional billable calls** for calendar units, delays, workshops, shift direction, deadlines, ambiguous instructions and mixed edits. Each change is checked against the entire expected diff.

```bash
(cd backend && ORVANE_ALLOCATIONS=1 uv run --locked pytest -v evals/orvane.py -k test_allocation)
(cd backend && ORVANE_DATES=1 uv run --locked pytest -v -s evals/orvane.py -k test_date)
```

Start with [the cross-role integration tests](backend/tests/test_api_contract.py), [matching examples](backend/tests/test_matching.py), [the queue triage](backend/tests/test_triage.py), [teams composed by hand](backend/tests/test_manual_team.py), [model validation tests](backend/tests/test_ai.py) and [hand-calculated metrics](backend/tests/test_reporting.py). The assistants are covered by [the tool loop](backend/tests/test_tool_loop.py), [the KPI tools against the SQL views](backend/tests/test_leadership_assistant.py), [the read-only simulations](backend/tests/test_line_explorer.py) and [the fallbacks without Mistral](backend/tests/test_ai_fallbacks.py). After changing the API contract, regenerate the OpenAPI snapshot and frontend types.

```bash
cd backend
uv run --locked python -m app.api.export_openapi
uv run --locked python -m app.api.export_types
```
