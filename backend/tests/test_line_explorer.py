"""The staffing manager's explorer: four read-only simulations bound to one line."""

import json
from datetime import date
from types import SimpleNamespace

import psycopg
import pytest
from fake_mistral import calls, sent, text, tool_results
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import concessions, db, matching, requests_data, simulations
from app.ai import explore
from app.ai.client import ToolRun
from app.ai.explore import NearMisses, NoArguments, Shift, levers
from app.api import schemas as s
from app.api.main import app

manager = TestClient(app, headers={"X-User-Id": "1"})
leader = TestClient(app, headers={"X-User-Id": "2"})
lead = TestClient(app, headers={"X-User-Id": "3"})

# Two seats in DACH from 8 February to 5 March 2027, no contract. One of four weeks is
# covered locally, everything with people from other regions.
SANDMOOR = "Sandmoor Pharma: prototype on Agent design"
# Four seats in DACH on a contract that ends on 21 May 2027.
HALVANE = "Halvane Motors: Factory copilot rollout"
INCOMPLETE = "Tessaly Bank: ML engineers"
ASK = {"messages": [{"role": "user", "content": "Compare remote work with a later start."}]}


def load(conn, title: str) -> tuple[s.RequestDetail, s.RequestLine]:
    """Read a seeded request and its first line by title, never by generated id.

    Args:
        conn: Connection to the seeded database.
        title: Exact title of the request.

    Returns:
        The request as the API reads it and its first line.
    """
    (request_id,) = conn.execute(
        "SELECT request_id FROM staffing_requests WHERE title = %s", (title,)
    ).fetchone()
    request = requests_data.detail(conn, request_id)
    return request, request.lines[0]


def business_state(conn) -> tuple:
    """Fingerprint every table a staffing decision could change.

    Args:
        conn: Connection to the seeded database.

    Returns:
        One hash per table, over all rows and columns.
    """
    return conn.execute(
        """SELECT (SELECT md5(string_agg(t::text, '|' ORDER BY line_id)) FROM request_lines t),
                  (SELECT md5(string_agg(t::text, '|' ORDER BY line_id, skill_id))
                   FROM line_skills t),
                  (SELECT md5(string_agg(t::text, '|' ORDER BY assignment_id)) FROM assignments t),
                  (SELECT md5(string_agg(t::text, '|' ORDER BY request_id))
                   FROM staffing_requests t),
                  (SELECT count(*) FROM proposals),
                  (SELECT count(*) FROM request_events)"""
    ).fetchone()


def test_every_simulation_runs_on_a_read_only_snapshot(conn):
    before = business_state(conn)
    with db.connect(snapshot=True) as reader:
        request, line = load(reader, SANDMOOR)
        tools = {tool.name: tool for tool in explore.tools(reader, request, line, 25)}
        results = [
            tools["simulate_remote"].run(NoArguments()),
            tools["simulate_date_shift"].run(Shift(shift_weeks=2)),
            tools["simulate_date_shift"].run(Shift(shift_weeks=-4)),
            tools["simulate_concessions"].run(NoArguments()),
            tools["inspect_near_misses"].run(NearMisses()),
            tools["inspect_near_misses"].run(NearMisses(include_remote=True)),
        ]
        # Postgres itself refuses any write on the connection the simulations share.
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            reader.execute("UPDATE request_lines SET start_date = start_date + 14")
        reader.rollback()
    assert len(tools) == 4 and all(results)
    assert json.dumps(results)  # Plain JSON: this is what the model reads.
    assert business_state(conn) == before
    assert conn.execute("SELECT count(*) FROM ai_calls").fetchone() == (0,)


def test_remote_lifts_only_the_region_requirement(conn):
    _, line = load(conn, SANDMOOR)
    now = simulations.current(conn, line)
    everywhere = simulations.remote(conn, line)
    solver = matching.options(conn, line.line_id, include_remote=True)

    assert (now["best_coverage_pct"], everywhere["best_coverage_pct"]) == (25, 100)
    assert everywhere["best_coverage_pct"] == max(option.coverage_pct for option in solver)
    assert everywhere["remote_already_allowed"] is False
    assert [team["title"] for team in everywhere["teams"]] == [option.title for option in solver]
    # Each person a team names comes with a profile, and some are based elsewhere.
    named = {a["name"] for team in everywhere["teams"] for a in team["assignments"]}
    assert named == {profile["name"] for profile in everywhere["profiles"]}
    assert {profile["region"] for profile in everywhere["profiles"]} - {"DACH"}


@pytest.mark.parametrize(
    ("weeks", "start", "end", "coverage"),
    [(-4, "2027-01-11", "2027-02-05", 100), (2, "2027-02-22", "2027-03-19", 0)],
)
def test_a_simulated_shift_equals_the_solver_on_really_moved_dates(
    conn, weeks, start, end, coverage
):
    request, line = load(conn, SANDMOOR)
    simulated = simulations.date_shift(conn, request, line, weeks)

    assert (simulated["new_start_date"], simulated["new_end_date"]) == (start, end)
    assert simulated["best_coverage_pct"] == coverage
    # This prototype has no contract, so there is no window to stay inside.
    assert request.contract is None
    assert (simulated["exceeds_contract"], simulated["contract_warning"]) == (None, None)
    assert load(conn, SANDMOOR)[1].start_date == date(2027, 2, 8)  # The line did not move.
    # Really move the line inside this test's rolled-back transaction, then solve again.
    conn.execute(
        """UPDATE request_lines SET start_date = start_date + %(days)s,
                                    end_date = end_date + %(days)s
           WHERE line_id = %(line)s""",
        {"days": 7 * weeks, "line": line.line_id},
    )
    moved = simulations.current(conn, load(conn, SANDMOOR)[1])
    assert {key: simulated[key] for key in moved} == moved


def test_a_shift_beyond_the_contract_is_flagged(conn):
    request, line = load(conn, HALVANE)
    later = simulations.date_shift(conn, request, line, 2)
    assert later["new_end_date"] == "2027-06-04" and later["exceeds_contract"] is True
    assert later["contract_warning"] == "4 Jun 2027 is outside the contract (after 21 May 2027)."
    earlier = simulations.date_shift(conn, request, line, -2)
    assert earlier["contract_warning"] == (
        "21 Dec 2026 is outside the contract (before 4 Jan 2027)."
    )


@pytest.mark.parametrize("weeks", [0, 5, -5, 1.5, "soon", None])
def test_a_shift_is_one_to_four_whole_weeks(weeks):
    with pytest.raises(ValidationError):
        Shift(shift_weeks=weeks)


def test_no_simulation_lets_the_model_choose_the_line():
    assert [Shift(shift_weeks=weeks).shift_weeks for weeks in (-4, -1, 1, 4)] == [-4, -1, 1, 4]
    offered = explore.tools(None, None, None, 0)
    assert [tool.name for tool in offered] == [
        "simulate_remote",
        "simulate_date_shift",
        "simulate_concessions",
        "inspect_near_misses",
    ]
    fields = {name for tool in offered for name in tool.arguments.model_fields}
    assert fields == {"shift_weeks", "include_remote"}
    for arguments in (NoArguments, Shift, NearMisses):
        with pytest.raises(ValidationError):
            arguments(shift_weeks=2, line_id=262)


def test_concession_simulation_reuses_the_concession_rules(conn):
    request, line = load(conn, SANDMOOR)
    simulated = simulations.concession_variants(conn, request, line)
    computed = concessions.variants(conn, line)

    assert len(simulated["variants"]) == len(computed) == 1
    [described], [variant] = simulated["variants"], computed
    assert described["kind"] == "lower_level" and described["skill"] == "Agent design"
    assert (described["required_level"], described["lowered_level"]) == ("Advanced", "Working")
    assert described["covered_fte_days"] == variant.covered_fte_days
    assert described["coverage_pct"] == simulated["best_coverage_pct"] == 49
    people = {profile["name"] for profile in simulated["profiles"]}
    assert set(described["people"]) == people == {a.full_name for a in variant.assignments}
    # People already fit the line as requested, so the concession flow refuses it.
    assert simulated["can_be_sent_to_account_lead"] is False
    assert simulated["why_not"] == concessions.blocker(conn, request, line)
    assert simulated["why_not"] == "People are available under the current requirements."

    # What the account lead declined is not simulated again.
    # Only the two fields the rule reads are set.
    declined = s.LineConcession.model_construct(variant_id=variant.variant_id, status="declined")
    refused = line.model_copy(update={"concession": declined})
    again = simulations.concession_variants(conn, request, refused)
    assert again["variants"] == [] and again["best_coverage_pct"] == 0
    assert again["can_be_sent_to_account_lead"] is False


@pytest.mark.parametrize(
    ("covered", "demand", "expected"), [(0, 20, 0), (9.8, 20, 49), (19.95, 20, 99), (20, 20, 100)]
)
def test_coverage_only_reaches_100_when_nothing_is_left_open(covered, demand, expected):
    assert simulations.coverage_pct(covered, demand) == expected


def test_near_misses_meet_every_level_but_are_not_free_every_day(conn):
    _, line = load(conn, SANDMOOR)
    local = simulations.near_misses(conn, line, include_remote=False)
    assert local["include_remote"] is False
    assert [person["name"] for person in local["near_misses"]] == [
        "Miriam Koch",
        "Lena Wagner",
        "Stefan Meyer",
    ]
    for person in local["near_misses"]:
        assert person["region"] == "DACH" and person["bio"]
        assert person["constraint_missed"] == "partial_availability"
        assert (person["free_days"], person["working_days"]) == (5, 20)
        assert person["days_not_free"] == 15
        assert person["unavailable"] == [
            {"from": "2027-02-15", "to": "2027-03-05", "why": "booked on other work"}
        ]
    everywhere = simulations.near_misses(conn, line, include_remote=True)["near_misses"]
    assert len(everywhere) == 5  # Never more than five people.
    reasons = {period["why"] for person in everywhere for period in person["unavailable"]}
    assert {"public holiday", "on leave"} <= reasons
    # Someone with no day at the requested FTE is unavailable, not a near miss.
    assert all(person["free_days"] > 0 for person in everywhere)


def test_a_person_free_at_exactly_the_requested_fte_is_not_reported_as_blocked(conn):
    _, line = load(conn, SANDMOOR)
    # 0.3 has no exact binary form: as a float against a Decimal it would look smaller.
    conn.execute("UPDATE request_lines SET fte = 0.3 WHERE line_id = %s", (line.line_id,))
    (anais,) = conn.execute(
        """UPDATE people SET country_code = 'DE', capacity_fte = 0.3
           WHERE full_name = 'Anaïs Nguyen' RETURNING person_id"""
    ).fetchone()
    conn.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (%s, %s, %s)",
        (anais, line.start_date, line.start_date),
    )
    _, line = load(conn, SANDMOOR)
    found = simulations.near_misses(conn, line, include_remote=False)["near_misses"]
    [described] = [person for person in found if person["name"] == "Anaïs Nguyen"]
    assert (described["free_days"], described["days_not_free"]) == (19, 1)
    assert described["unavailable"] == [
        {"from": "2027-02-08", "to": "2027-02-08", "why": "on leave"}
    ]


def test_one_level_below_counts_only_for_a_recorded_skill_and_a_free_person(conn):
    _, line = load(conn, SANDMOOR)
    # Anaïs Nguyen is free on every working day and an Expert where Advanced is asked.
    # Base her in Germany so that she belongs to the line's own region.
    anais, agent_design = conn.execute(
        """SELECT person_id, skill_id FROM people CROSS JOIN skills
           WHERE full_name = 'Anaïs Nguyen' AND name = 'Agent design'"""
    ).fetchone()
    conn.execute("UPDATE people SET country_code = 'DE' WHERE person_id = %s", (anais,))

    def miss() -> dict | None:
        found = simulations.near_misses(conn, line, include_remote=False)["near_misses"]
        return next((person for person in found if person["name"] == "Anaïs Nguyen"), None)

    def record(level: int) -> None:
        conn.execute(
            "UPDATE person_skills SET level = %s WHERE person_id = %s AND skill_id = %s",
            (level, anais, agent_design),
        )

    assert miss() is None  # She qualifies as requested: nothing is missed.
    record(1)
    described = miss()
    assert described["constraint_missed"] == "one_level_below"
    assert (described["skill"], described["level"]) == ("Agent design", "Working")
    assert described["required_level"] == "Advanced" and "unavailable" not in described
    assert described["free_days"] == described["working_days"] == 20
    # One day of leave adds a second failed constraint: she is no longer a near miss.
    conn.execute(
        "INSERT INTO time_off(person_id, start_date, end_date) VALUES (%s, %s, %s)",
        (anais, line.start_date, line.start_date),
    )
    assert miss() is None
    record(3)
    assert miss()["constraint_missed"] == "partial_availability"
    assert miss()["unavailable"] == [{"from": "2027-02-08", "to": "2027-02-08", "why": "on leave"}]
    conn.execute("DELETE FROM time_off WHERE person_id = %s", (anais,))
    conn.execute(
        "DELETE FROM person_skills WHERE person_id = %s AND skill_id = %s", (anais, agent_design)
    )
    assert miss() is None  # An unrecorded skill is not "one level below".


def simulated(name: str, coverage: int = 0, sendable: bool = False) -> ToolRun:
    """Build the trace of one simulation as the lever rule reads it.

    Args:
        name: Tool that ran.
        coverage: Best coverage the simulation reached.
        sendable: Whether the concession flow accepts the line.

    Returns:
        A tool run carrying only the figures the rule uses.
    """
    result = {"best_coverage_pct": coverage, "can_be_sent_to_account_lead": sendable}
    return ToolRun(name, NoArguments(), result)


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        ([], []),
        ([simulated("inspect_near_misses")], []),
        ([simulated("simulate_remote", 100)], ["enable_remote"]),
        # Moving the dates gains four points where remote work covers everything.
        (
            [simulated("simulate_remote", 100), simulated("simulate_date_shift", 64)],
            ["enable_remote"],
        ),
        # The best of several shifts counts, and moving dates is the account lead's call.
        (
            [simulated("simulate_date_shift", 0), simulated("simulate_date_shift", 100)],
            ["shift_dates", "ask_lead"],
        ),
        ([simulated("simulate_concessions", 80, sendable=True)], ["concession"]),
        ([simulated("simulate_concessions", 80)], ["ask_lead"]),
        (
            [simulated("simulate_remote", 100), simulated("simulate_concessions", 100, True)],
            ["enable_remote", "concession"],
        ),
        # Nothing beats today's 60 %: only the account lead can change the need.
        ([simulated("simulate_remote", 60), simulated("simulate_date_shift", 40)], ["ask_lead"]),
    ],
)
def test_levers_follow_the_simulations_that_ran(runs, expected):
    assert levers(SimpleNamespace(remote_ok=False), 60, runs) == expected


def test_remote_is_no_lever_on_a_line_that_already_allows_it():
    runs = [simulated("simulate_remote", 100)]
    assert levers(SimpleNamespace(remote_ok=True), 60, runs) == []


def test_only_a_staffing_manager_may_explore_a_complete_line(conn):
    path = f"/api/lines/{load(conn, SANDMOOR)[1].line_id}/explore"
    incomplete = f"/api/lines/{load(conn, INCOMPLETE)[1].line_id}/explore"
    assert TestClient(app).post(path, json=ASK).status_code == 401
    assert lead.post(path, json=ASK).status_code == 403
    assert leader.post(path, json=ASK).status_code == 403
    assert manager.post("/api/lines/999999/explore", json=ASK).status_code == 404
    assert manager.post(incomplete, json=ASK).status_code == 409
    assert manager.post(path, json={"messages": []}).status_code == 422
    # The manager passes every check and stops at the missing Mistral key.
    assert manager.post(path, json=ASK).status_code == 503
    assert conn.execute("SELECT count(*) FROM ai_calls").fetchone() == (0,)


def test_explore_answers_from_simulations_and_changes_nothing(database, mistral):
    request, line = load(database, SANDMOOR)
    before = business_state(database)
    requested = [
        ("simulate_remote", {}),
        ("simulate_date_shift", {"shift_weeks": 2}),
        ("simulate_date_shift", {"shift_weeks": 0}),
        ("simulate_remote", {"line_id": 262}),
    ]
    mistral.side_effect = [calls(*requested), text("Remote work covers the whole need.")]
    response = manager.post(f"/api/lines/{line.line_id}/explore", json=ASK)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "answer": "Remote work covers the whole need.",
        "tools_used": [
            {"name": "simulate_remote", "arguments": {}},
            {"name": "simulate_date_shift", "arguments": {"shift_weeks": 2}},
        ],
        "suggested_levers": ["enable_remote"],
        "ai": {"model": "mistral-medium-2604", "latency_ms": response.json()["ai"]["latency_ms"]},
    }
    first = sent(mistral, 0)
    assert [tool["function"]["name"] for tool in first["tools"]] == [
        "simulate_remote",
        "simulate_date_shift",
        "simulate_concessions",
        "inspect_near_misses",
    ]
    context = json.loads(first["messages"][-1]["content"])["context"]
    assert context["request"]["title"] == SANDMOOR
    assert context["request"]["original_message"] == request.raw_text
    assert (context["line"]["region"], context["line"]["remote_allowed"]) == ("DACH", False)
    assert context["line"]["line_id"] == line.line_id
    # Nobody is confirmed on the need, although the solver could cover a quarter of it.
    assert context["line"]["booked"] == {
        "state": "not_staffed",
        "coverage_pct": 0,
        "uncovered": [{"from": "2027-02-08", "to": "2027-03-05", "missing_fte": 2.0}],
    }
    assert context["feasible_today"]["best_coverage_pct"] == 25
    remote, shifted, no_shift, other_line = tool_results(mistral)
    # Code compares each simulation with today's 25 %: the model never subtracts.
    assert (remote["best_coverage_pct"], remote["coverage_change_points"]) == (100, 75)
    assert (shifted["new_start_date"], shifted["best_coverage_pct"]) == ("2027-02-22", 0)
    assert (shifted["feasible_today_pct"], shifted["coverage_change_points"]) == (25, -25)
    assert no_shift["error"] == other_line["error"] == "Invalid arguments."
    # Only the audit row is written, tied to the request that owns the line.
    assert business_state(database) == before
    assert database.execute(
        """SELECT request_id, purpose, model, input_tokens, output_tokens, tool_calls, succeeded
           FROM ai_calls"""
    ).fetchall() == [
        (request.request_id, "staffing_explore", "mistral-medium-2604", 200, 20, 4, True)
    ]
