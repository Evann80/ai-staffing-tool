"""The generated dataset has the shape the demo relies on. No database needed."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.seed import reference as ref
from app.seed.generate import generate
from app.seed.rows import Dataset, RequestLine
from app.seed.scenarios import forecast_period

TODAY = date(2026, 12, 11)
REGION_OF_COUNTRY = {country.code: country.region for country in ref.COUNTRIES}


@pytest.fixture(scope="module")
def data() -> Dataset:
    """Generate the dataset once for the whole module.

    Returns:
        The dataset for seed 42 as of `TODAY`.
    """
    return generate(seed=42, today=TODAY)


def person_id(data: Dataset, full_name: str) -> int:
    """Find a person by name.

    Args:
        data: The generated dataset.
        full_name: Exact first and last name.

    Returns:
        The id of the person.
    """
    return next(p.person_id for p in data.people if p.full_name == full_name)


def load_on(data: Dataset, person: int, day: date) -> Decimal:
    """Sum the confirmed FTE of a person on one day.

    Args:
        data: The generated dataset.
        person: Id of the person.
        day: The day to look at.

    Returns:
        The total allocation, 0 when the person has no assignment that day.
    """
    return sum(
        (
            a.fte
            for a in data.assignments
            if a.person_id == person
            and a.status == "confirmed"
            and a.start_date <= day <= a.end_date
        ),
        Decimal(0),
    )


def lines_of(data: Dataset, title_start: str) -> list[RequestLine]:
    """Find the lines of a planted request.

    Args:
        data: The generated dataset.
        title_start: Start of the title of the request, for example the customer.

    Returns:
        The lines of the first request whose title starts with that text.
    """
    request = next(r for r in data.staffing_requests if r.title.startswith(title_start))
    return [line for line in data.request_lines if line.request_id == request.request_id]


# The generator ----------------------------------------------------------------------------


def test_same_seed_and_day_give_the_same_rows(data: Dataset) -> None:
    assert generate(seed=42, today=TODAY) == data


def test_another_seed_gives_other_rows(data: Dataset) -> None:
    assert generate(seed=7, today=TODAY).people != data.people


def test_volumes(data: Dataset) -> None:
    assert len(data.regions) == 5
    assert len(data.skills) == 35
    assert 400 <= len(data.people) <= 440
    assert 35 <= len(data.customers) <= 45
    assert 70 <= len(data.contracts) <= 100


def test_calendar_has_one_row_per_day(data: Dataset) -> None:
    days = [row.day for row in data.calendar]
    assert days[0] == date(TODAY.year - 1, 1, 1)
    assert days[-1] == date(TODAY.year + 2, 12, 31)
    assert len(days) == (days[-1] - days[0]).days + 1
    assert all(row.is_weekday == (row.day.weekday() < 5) for row in data.calendar)


def test_names_are_unique(data: Dataset) -> None:
    assert len({p.full_name for p in data.people}) == len(data.people)
    assert len({c.name for c in data.customers}) == len(data.customers)
    assert len({u.email for u in data.users}) == len(data.users)


def test_every_region_has_people_and_customers(data: Dataset) -> None:
    people = Counter(REGION_OF_COUNTRY[p.country_code] for p in data.people)
    customers = Counter(REGION_OF_COUNTRY[c.country_code] for c in data.customers)
    assert set(people) == set(customers) == set(ref.REGIONS)
    assert people.most_common(1)[0][0] == "FR"


def test_three_people_in_four_are_staffed_on_a_contract_today(data: Dataset) -> None:
    line_request = {line.line_id: line.request_id for line in data.request_lines}
    contract_of = {r.request_id: r.contract_id for r in data.staffing_requests}
    staffed = {
        a.person_id
        for a in data.assignments
        if a.start_date <= TODAY <= a.end_date and contract_of[line_request[a.line_id]]
    }
    assert 0.70 <= len(staffed) / len(data.people) <= 0.80


# Rules every row must respect -------------------------------------------------------------


def test_nobody_is_booked_beyond_their_capacity(data: Dataset) -> None:
    capacity = {p.person_id: p.capacity_fte for p in data.people}
    # The load of a person only goes up on a day an assignment starts.
    for assignment in data.assignments:
        load = load_on(data, assignment.person_id, assignment.start_date)
        assert load <= capacity[assignment.person_id], assignment


def test_assignments_stay_inside_the_dates_of_their_line(data: Dataset) -> None:
    lines = {line.line_id: line for line in data.request_lines}
    for assignment in data.assignments:
        line = lines[assignment.line_id]
        assert line.start_date <= assignment.start_date <= assignment.end_date <= line.end_date


def test_a_line_never_has_more_people_than_it_asks_for(data: Dataset) -> None:
    staffed = Counter(a.line_id for a in data.assignments)
    for line in data.request_lines:
        assert staffed[line.line_id] <= (line.headcount or 0), line


def test_assigned_people_have_the_required_skill(data: Dataset) -> None:
    level = {(ps.person_id, ps.skill_id): ps.level for ps in data.person_skills}
    required = defaultdict(list)
    for line_skill in data.line_skills:
        if line_skill.required:
            required[line_skill.line_id].append(line_skill)
    for assignment in data.assignments:
        for need in required[assignment.line_id]:
            assert level.get((assignment.person_id, need.skill_id), 0) >= need.min_level, assignment


def test_only_confirmed_requests_have_people_assigned(data: Dataset) -> None:
    line_request = {line.line_id: line.request_id for line in data.request_lines}
    with_people = {line_request[a.line_id] for a in data.assignments}
    for request in data.staffing_requests:
        assert (request.status == "confirmed") == (request.request_id in with_people), request


def test_some_confirmed_requests_still_have_open_seats(data: Dataset) -> None:
    status = {r.request_id: r.status for r in data.staffing_requests}
    staffed = Counter(a.line_id for a in data.assignments)
    partly_staffed = {
        line.request_id
        for line in data.request_lines
        if status[line.request_id] == "confirmed" and staffed[line.line_id] < line.headcount
    }
    assert len(partly_staffed) >= 10


# Public holidays --------------------------------------------------------------------------


def test_holidays_differ_by_country(data: Dataset) -> None:
    holidays = {(h.country_code, h.day) for h in data.holidays}
    bastille_day, good_friday, easter_monday = (
        date(2027, 7, 14),
        date(2027, 3, 26),
        date(2027, 3, 29),
    )
    assert ("FR", bastille_day) in holidays
    assert ("DE", bastille_day) not in holidays
    assert ("DE", good_friday) in holidays
    assert ("FR", good_friday) not in holidays  # a holiday in Alsace-Moselle only
    assert ("FR", easter_monday) in holidays
    assert ("US", easter_monday) not in holidays
    assert {h.country_code for h in data.holidays} == {c.code for c in ref.COUNTRIES}


# Planted scenarios ------------------------------------------------------------------------


def test_forecasting_is_rare(data: Dataset) -> None:
    forecasting = next(s.skill_id for s in data.skills if s.name == ref.FORECASTING)
    holders = [ps for ps in data.person_skills if ps.skill_id == forecasting]
    assert len(holders) == 9


def test_the_best_specialist_is_free_for_part_of_the_forecast_period_only(data: Dataset) -> None:
    start, end = forecast_period(TODAY)
    assert (start, end) == (date(2027, 3, 1), date(2027, 4, 30))
    ines = person_id(data, "Inès Marchetti")
    assert load_on(data, ines, start) == 1
    assert load_on(data, ines, start + timedelta(days=18)) == 1
    assert load_on(data, ines, start + timedelta(days=21)) == 0
    assert load_on(data, ines, end) == 0


def test_the_workshop_is_one_hour_on_one_day(data: Dataset) -> None:
    (line,) = lines_of(data, "Halden Assurance")
    assert line.fte == ref.ONE_HOUR
    assert line.start_date == line.end_date == date(2027, 1, 12)  # second Tuesday of January


def test_one_request_is_missing_information(data: Dataset) -> None:
    incomplete = [r for r in data.staffing_requests if r.status == "needs_info"]
    assert len(incomplete) == 1
    (line,) = lines_of(data, incomplete[0].title)
    assert line.headcount is None and line.fte is None and line.end_date is None


def test_dach_has_nine_open_seats_next_month(data: Dataset) -> None:
    lines = lines_of(data, "Halvane Motors")
    assert sum(line.headcount for line in lines) == 9
    assert {line.region_code for line in lines} == {"DACH"}
    assert {line.start_date for line in lines} == {date(2027, 1, 4)}
    assert not [a for a in data.assignments if a.line_id in {line.line_id for line in lines}]


def test_extending_the_pilot_double_books_one_of_its_two_people(data: Dataset) -> None:
    (line,) = lines_of(data, "Corwen Retail")
    oliver, grace = person_id(data, "Oliver Whitfield"), person_id(data, "Grace Adeyemi")
    monday_after = line.end_date + timedelta(days=3)
    assert load_on(data, oliver, line.end_date) == 1
    assert load_on(data, oliver, monday_after) == 1
    assert load_on(data, grace, line.end_date) == 1
    assert load_on(data, grace, monday_after) == 0
