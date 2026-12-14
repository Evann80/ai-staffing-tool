"""Exercise line replacement against the seeded people and customer calendars."""

from datetime import date

import pytest
from fastapi import HTTPException
from psycopg import Connection

from app.matching import candidates, half_time, options, person_fit


@pytest.fixture
def forecast(conn: Connection) -> int:
    """Create the two-seat Orvane forecast request used in the demo.

    Args:
        conn: Test transaction containing the seeded customer and contract.

    Returns:
        The id of the new line requiring advanced forecasting skills in France.
    """
    request_id = conn.execute(
        """
        INSERT INTO staffing_requests
            (customer_id, contract_id, engagement_type, requested_by, title, raw_text, status)
        SELECT customer_id, contract_id, 'delivery', account_lead_id, 'Forecasting', 'Pilot',
               'ready_to_staff'
        FROM customers c JOIN contracts USING (customer_id)
        WHERE c.name = 'Orvane Energy' RETURNING request_id
        """
    ).fetchone()[0]
    line_id = conn.execute(
        """
        INSERT INTO request_lines
            (request_id, label, headcount, fte, start_date, end_date, region_code)
        VALUES (%s, 'Forecasting', 2, 1, '2027-03-01', '2027-04-30', 'FR') RETURNING line_id
        """,
        [request_id],
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO line_skills SELECT %s, skill_id, true, 2 FROM skills
           WHERE name = 'Forecasting'""",
        [line_id],
    )
    return line_id


def test_candidate_bar_and_partial_capacity(conn: Connection, forecast: int) -> None:
    result = candidates(conn, forecast)
    assert result.working_days == 44
    assert result.hidden_out_of_region == 2
    people = {c.person.full_name: c for c in result.candidates}
    assert {name: c.free_days for name, c in people.items()} == {
        "Bastien Leroux": 44,
        "Karim Haddad": 34,
        "Inès Marchetti": 29,
        "Hélène Carpentier": 0,
    }
    assert people["Hélène Carpentier"].free_fte == 0.5
    assert people["Hélène Carpentier"].partial_days == 44
    assert people["Karim Haddad"].partial_days == 0
    assert [s.kind for s in people["Hélène Carpentier"].availability] == [
        "partly_booked",
        "holiday",
        "partly_booked",
    ]
    assert [s.kind for s in people["Karim Haddad"].availability] == [
        "free",
        "holiday",
        "free",
        "leave",
        "free",
    ]
    scores = [c.score for c in result.candidates]
    assert scores == sorted(scores, reverse=True)
    assert people["Bastien Leroux"].score == 83

    start, end = date(2027, 3, 19), date(2027, 3, 22)
    window = candidates(conn, forecast, start=start, end=end)
    assert window.working_days == 2
    specialist = next(c for c in window.candidates if c.person.full_name == "Inès Marchetti")
    assert specialist.free_days == 1
    assert [(s.kind, s.start_date, s.end_date) for s in specialist.availability] == [
        ("booked", start, start),
        ("free", date(2027, 3, 20), end),
    ]


def test_continuity_and_early_handover_are_distinct_full_plans(
    conn: Connection, forecast: int
) -> None:
    plans = options(conn, forecast)
    assert plans == options(conn, forecast)
    assert [p.key for p in plans] == ["A", "B", "C"]
    first, specialist, early = plans
    assert first.coverage_pct == early.coverage_pct == 100
    assert first.short_days == early.short_days == 0
    assert {(a.full_name, a.start_date, a.end_date, a.fte) for a in first.assignments} == {
        ("Bastien Leroux", date(2027, 3, 1), date(2027, 4, 30), 1),
        ("Karim Haddad", date(2027, 3, 1), date(2027, 4, 9), 1),
        ("Inès Marchetti", date(2027, 4, 12), date(2027, 4, 30), 1),
    }
    assert any(
        a.full_name == "Inès Marchetti" and a.start_date == date(2027, 3, 22)
        for a in early.assignments
    )
    # A half-time expert for the first 15 working days costs 7.5 of 88 FTE-days.
    assert not first.uncovered and not early.uncovered
    [gap] = specialist.uncovered
    assert (gap.start_date, gap.end_date, gap.fte) == (date(2027, 3, 1), date(2027, 3, 19), 0.5)
    assert "Hélène Carpentier covers 0.5 FTE through 19 Mar" in specialist.rationale
    assert "Inès Marchetti takes over at 1 FTE on 22 Mar" in specialist.rationale
    assert specialist.short_days == 7.5
    assert specialist.coverage_pct == 91
    assert any(a.fte == 0.5 for a in specialist.assignments)


def test_manager_can_allow_remote_without_editing_the_line(conn: Connection, forecast: int) -> None:
    # Only the German expert has full capacity in the first week at this level.
    conn.execute("UPDATE line_skills SET min_level = 3 WHERE line_id = %s", [forecast])
    local = candidates(conn, forecast)
    remote = candidates(conn, forecast, include_remote=True)
    assert local.hidden_out_of_region == 1
    assert remote.hidden_out_of_region == 0
    assert {c.person.region_code for c in remote.candidates} == {"FR", "DACH"}
    assert all(c.skill_matches[0].level == 3 for c in remote.candidates)

    plans = options(conn, forecast, True)
    assert plans[0].short_days < options(conn, forecast)[0].short_days
    # Good Friday is a German holiday, but a working day for this French customer.
    german = next(c.person.person_id for c in remote.candidates if c.person.country_code == "DE")
    assert any(a.person_id == german for a in plans[0].assignments)
    assert not any(
        a.person_id == german and a.start_date <= date(2027, 3, 26) <= a.end_date
        for plan in plans
        for a in plan.assignments
    )
    assert candidates(conn, forecast) == local
    conn.execute("UPDATE request_lines SET remote_ok = true WHERE line_id = %s", [forecast])
    assert candidates(conn, forecast) == remote
    assert options(conn, forecast) == plans


def test_named_check_explains_exclusions_without_changing_the_ranking(
    conn: Connection, forecast: int
) -> None:
    local = candidates(conn, forecast)
    remote = candidates(conn, forecast, True)
    german = next(c.person.person_id for c in remote.candidates if c.person.country_code == "DE")
    fit = person_fit(conn, forecast, german, False)
    assert fit.assignment is None
    assert any("region" in reason for reason in fit.blockers)
    assert any("multiple seats" in reason for reason in fit.blockers)
    assert fit.candidate.total_days == 44
    conn.execute("UPDATE line_skills SET min_level=3 WHERE line_id=%s", [forecast])
    bastien = next(
        c.person.person_id for c in local.candidates if c.person.full_name == "Bastien Leroux"
    )
    fit = person_fit(conn, forecast, bastien, True)
    assert fit.candidate.free_days == 44
    assert any("Forecasting" in reason for reason in fit.blockers)
    assert bastien not in {c.person.person_id for c in candidates(conn, forecast, True).candidates}
    conn.execute("UPDATE line_skills SET min_level=2 WHERE line_id=%s", [forecast])
    assert candidates(conn, forecast) == local


def test_optional_skills_affect_rank_and_mandatory_minima_all_apply(
    conn: Connection, forecast: int
) -> None:
    original = candidates(conn, forecast).candidates
    part_timer = next(c for c in original if c.free_days == 0)
    assert original[0] != part_timer
    skill = conn.execute(
        """INSERT INTO skills(name, category, description)
           VALUES ('Calibration', 'Modelling', 'A new skill') RETURNING skill_id"""
    ).fetchone()[0]
    conn.execute("INSERT INTO line_skills VALUES (%s, %s, false, 2)", [forecast, skill])
    conn.execute(
        "INSERT INTO person_skills VALUES (%s, %s, 3), (%s, %s, 1)",
        [part_timer.person.person_id, skill, original[0].person.person_id, skill],
    )
    people = candidates(conn, forecast).candidates
    assert len(people) == len(original)
    assert any(c.skill_matches[1].level == 0 for c in people)
    assert people[0].person == part_timer.person

    conn.execute("UPDATE line_skills SET required = true WHERE line_id = %s", [forecast])
    [expert] = candidates(conn, forecast).candidates
    assert expert.person == part_timer.person
    assert all(s.level >= s.min_level for s in expert.skill_matches)
    [only] = options(conn, forecast)
    assert only.short_days == 66
    assert only.coverage_pct == 25
    assert only.assignments[0].person_id == expert.person.person_id


def test_sibling_proposal_replaces_the_whole_line_and_other_requests_stay_confirmed(
    conn: Connection, forecast: int
) -> None:
    person = conn.execute(
        """UPDATE people SET capacity_fte = 0.8 WHERE full_name = 'Bastien Leroux'
           RETURNING person_id"""
    ).fetchone()[0]
    sibling = conn.execute(
        """INSERT INTO request_lines(request_id, label, headcount, fte, start_date, end_date,
                                     region_code)
           SELECT request_id, 'Review', 1, 0.5, start_date, end_date, region_code
           FROM request_lines WHERE line_id = %s RETURNING line_id""",
        [forecast],
    ).fetchone()[0]
    other = conn.execute(
        "SELECT line_id FROM request_lines WHERE label = 'Paris modelling'"
    ).fetchone()[0]
    first, middle, last = date(2027, 3, 1), date(2027, 3, 2), date(2027, 3, 3)
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO assignments(line_id, person_id, start_date, end_date, fte, status)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [
                (forecast, person, first, last, 0.5, "confirmed"),
                (forecast, person, first, last, 0.5, "proposed"),
                (sibling, person, first, last, 0.5, "confirmed"),
                (sibling, person, middle, middle, 0.125, "proposed"),
                (other, person, first, last, 0.125, "confirmed"),
                (other, person, first, last, 0.25, "proposed"),
                (other, person, first, last, 0.5, "released"),
            ],
        )
    conn.execute("UPDATE request_lines SET end_date = %s WHERE line_id = %s", [last, forecast])
    people = candidates(conn, forecast).candidates
    candidate = next(c for c in people if c.person.person_id == person)
    assert [s.free_fte for s in candidate.availability] == [0.675, 0.55, 0.675]
    plan = options(conn, forecast)[0]
    assert plan.short_days == 1.1
    assert [(a.start_date, a.fte) for a in plan.assignments if a.person_id == person] == [
        (first, 0.675),
        (middle, 0.55),
        (last, 0.675),
    ]


def test_one_hour_workshop_has_equal_coverage_alternatives(conn: Connection) -> None:
    line = conn.execute(
        "SELECT line_id FROM request_lines WHERE label = 'Executive workshop'"
    ).fetchone()[0]
    first, second = options(conn, line)
    assert first.assignments != second.assignments
    for plan in (first, second):
        [assignment] = plan.assignments
        assert assignment.start_date == assignment.end_date
        assert assignment.fte == 0.125
        assert plan.coverage_pct == 100
        assert plan.short_days == 0


def test_no_eligible_person_returns_no_option(conn: Connection, forecast: int) -> None:
    conn.execute("UPDATE request_lines SET region_code = 'APAC' WHERE line_id = %s", [forecast])
    assert candidates(conn, forecast).candidates == []
    assert options(conn, forecast) == []


def test_reject_unknown_and_incomplete_lines(conn: Connection) -> None:
    incomplete = conn.execute("SELECT line_id FROM request_lines WHERE fte IS NULL").fetchone()[0]
    for read in (candidates, options):
        with pytest.raises(HTTPException) as missing:
            read(conn, -1)
        assert missing.value.status_code == 404
        with pytest.raises(HTTPException) as invalid:
            read(conn, incomplete)
        assert invalid.value.status_code == 422


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2027, 2, 28), None),
        (None, date(2027, 5, 1)),
        (date(2027, 3, 4), date(2027, 3, 3)),
        (date(2027, 3, 27), date(2027, 3, 29)),
    ],
)
def test_reject_invalid_or_closed_window(
    conn: Connection, forecast: int, start: date | None, end: date | None
) -> None:
    with pytest.raises(HTTPException) as error:
        candidates(conn, forecast, start=start, end=end)
    assert error.value.status_code == 422


def test_replacement_checks_actual_rate_and_skips_customer_holidays(conn, forecast):
    from app.matching import replacements

    # Easter Monday (March 29) and the weekend are not working days in France.
    window = (date(2027, 3, 26), date(2027, 3, 30))
    half_time = replacements(conn, forecast, *window, 0.5)
    full_time = replacements(conn, forecast, *window, 1)
    assert "Hélène Carpentier" in {c.person.full_name for c in half_time}
    assert "Hélène Carpentier" not in {c.person.full_name for c in full_time}
    assert "Inès Marchetti" in {c.person.full_name for c in full_time}


def test_lowered_level_is_simulated_without_editing_the_line(
    conn: Connection, forecast: int
) -> None:
    skill = conn.execute(
        "SELECT skill_id FROM line_skills WHERE line_id=%s", [forecast]
    ).fetchone()[0]
    conn.execute("UPDATE line_skills SET min_level=3 WHERE line_id=%s", [forecast])
    experts = {a.full_name for plan in options(conn, forecast) for a in plan.assignments}
    assert experts and "Bastien Leroux" not in experts

    lowered = options(conn, forecast, lowered_skill_id=skill)
    assert "Bastien Leroux" in {a.full_name for plan in lowered for a in plan.assignments}
    assert lowered[0].coverage_pct > options(conn, forecast)[0].coverage_pct
    assert conn.execute(
        "SELECT min_level, required FROM line_skills WHERE line_id=%s", [forecast]
    ).fetchall() == [(3, True)]


def test_an_unrecorded_skill_never_satisfies_a_lowered_requirement(
    conn: Connection, forecast: int
) -> None:
    skill = conn.execute(
        "SELECT skill_id FROM line_skills WHERE line_id=%s", [forecast]
    ).fetchone()[0]
    conn.execute("UPDATE line_skills SET min_level=1 WHERE line_id=%s", [forecast])
    assert options(conn, forecast, lowered_skill_id=skill) == options(conn, forecast)
    with_level = conn.execute(
        "SELECT count(*) FROM person_skills WHERE skill_id=%s", [skill]
    ).fetchone()[0]
    assert len(candidates(conn, forecast, True).candidates) <= with_level


def test_half_time_keeps_people_below_the_level_who_are_free_every_working_day(
    conn: Connection, forecast: int
) -> None:
    conn.execute("UPDATE request_lines SET headcount=1 WHERE line_id=%s", [forecast])
    qualified = {c.person.person_id: c for c in candidates(conn, forecast).candidates}
    free = half_time(conn, forecast)
    ids = [person.person.person_id for person in free]
    assert ids == sorted(ids)
    # Levels are not filtered: someone without forecasting is listed with level 0.
    assert any(person.skill_matches[0].level == 0 for person in free)
    assert all(person.person.region_code == "FR" for person in free)
    # Half of the seat must be free on each of the 44 working days.
    assert all(person.free_fte >= 0.5 and person.total_days == 44 for person in free)
    assert all(person.free_days + person.partial_days == 44 for person in free)
    by_name = {c.person.full_name: c.person.person_id for c in qualified.values()}
    assert by_name["Hélène Carpentier"] in ids and by_name["Bastien Leroux"] in ids
    assert by_name["Karim Haddad"] not in ids
