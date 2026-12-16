"""A change of plan stays under review until the bookings fit the revised need."""

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from app.api.main import app
from app.request_coverage import outdated_lines

manager = TestClient(app, headers={"X-User-Id": "1"})
lead = TestClient(app, headers={"X-User-Id": "3"})


def post(client: TestClient, path: str, body: dict | None = None) -> dict:
    """Submit an action as the selected demo user and verify that it succeeded.

    Args:
        client: Test client carrying the caller's demo identity.
        path: Endpoint path relative to /api.
        body: JSON payload, defaulting to an empty object.

    Returns:
        The decoded response body.
    """
    response = client.post("/api" + path, json=body or {})
    assert response.status_code in (200, 201), response.text
    return response.json()


def review(path: str) -> dict:
    """Read the request as the staffing manager sees it.

    Args:
        path: Request path relative to /api.

    Returns:
        The request detail, including the version needed to confirm.
    """
    return manager.get("/api" + path).json()


def propose(line_id: int, person_id: int) -> None:
    """Check one person against the current need and stage them as the draft.

    Args:
        line_id: Need to staff.
        person_id: Person selected by the staffing manager.
    """
    check = f"/lines/{line_id}/people/{person_id}"
    fit = manager.get("/api" + check).json()
    assert fit["blockers"] == []
    post(manager, check + "/propose", {"event_id": fit["event_id"], "include_remote": False})


def confirm(path: str) -> dict:
    """Confirm the version of the request that the staffing manager currently sees.

    Args:
        path: Request path relative to /api.

    Returns:
        The request id and its status after confirmation.
    """
    return post(manager, path + "/confirm", {"event_id": review(path)["event_id"]})


def free_person(line_id: int, *, excluding: int | None = None) -> int:
    """Pick the best ranked person who is free on every working day of the need.

    Args:
        line_id: Need to staff.
        excluding: Person to skip, such as the one already booked.

    Returns:
        The person id.
    """
    candidates = manager.get(f"/api/lines/{line_id}/candidates").json()["candidates"]
    return next(
        c["person"]["person_id"]
        for c in candidates
        if c["free_days"] == c["total_days"] and c["person"]["person_id"] != excluding
    )


def booked_request(start: str, end: str) -> tuple[str, int, int]:
    """Create a one-seat, full-time Orvane request and confirm one person on all of it.

    Args:
        start: First day of the need.
        end: Last day of the need.

    Returns:
        The request path relative to /api, the line id and the booked person id.
    """
    customers = lead.get("/api/customers").json()
    customer_id = next(c["customer_id"] for c in customers if c["name"] == "Orvane Energy")
    [contract] = lead.get(f"/api/customers/{customer_id}/contracts").json()
    skills = {skill["name"]: skill["skill_id"] for skill in lead.get("/api/skills").json()}
    body = {
        "customer_id": customer_id,
        "contract_id": contract["contract_id"],
        "engagement_type": "delivery",
        "title": "Forecasting sprint",
        "raw_text": "One forecasting engineer in March.",
        "lines": [
            {
                "label": "Forecasting",
                "start_date": start,
                "end_date": end,
                "headcount": 1,
                "fte": 1,
                "region_code": "FR",
                "skills": [{"skill_id": skills["Forecasting"], "min_level": 2}],
            }
        ],
    }
    path = f"/requests/{post(lead, '/requests', body)['request_id']}"
    line_id = review(path)["lines"][0]["line_id"]
    person_id = free_person(line_id)
    propose(line_id, person_id)
    assert confirm(path)["status"] == "confirmed"
    return path, line_id, person_id


def change_plan(path: str, line_id: int, **fields: str | float) -> dict:
    """Send a manual change of plan as the account lead.

    Args:
        path: Request path relative to /api.
        line_id: Need to revise.
        **fields: New dates or allocation.

    Returns:
        The outcome of applying the change, with the resulting request status.
    """
    draft = post(lead, path + "/plan-change", {"line_id": line_id, **fields})
    return post(lead, f"/proposals/{draft['proposal_id']}/apply")


def bookings(path: str) -> list[tuple[int, str, str, float, str]]:
    """List who holds or is proposed for the single need of a request.

    Args:
        path: Request path relative to /api.

    Returns:
        Person id, dates, FTE and status of each assignment that is not released.
    """
    return [
        (a["person"]["person_id"], a["start_date"], a["end_date"], a["fte"], a["status"])
        for a in review(path)["lines"][0]["assignments"]
    ]


def test_the_seed_has_no_outdated_bookings(conn: Connection):
    request_ids = [row[0] for row in conn.execute("SELECT request_id FROM staffing_requests")]
    assert outdated_lines(conn, request_ids) == set()


def test_removing_the_draft_of_a_reduced_need_keeps_the_review_open(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    assert change_plan(path, line_id, end_date="2027-03-05", fte=0.5)["status"] == "proposed"
    assert bookings(path) == [
        (person, "2027-03-01", "2027-03-12", 1.0, "confirmed"),
        (person, "2027-03-01", "2027-03-05", 0.5, "proposed"),
    ]

    # The old booking holds 10 FTE-days for a need of 2.5: removing the draft cannot close this.
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "proposed"
    pending = review(path)
    assert pending["status"] == lead.get("/api" + path).json()["status"] == "proposed"
    assert pending["lines"][0]["outdated_bookings"] is True
    assert pending["confirmation_coverage"]["covered_fte_days"] == 0
    assert pending["confirmation_coverage"]["remaining_fte_days"] == 2.5

    # Selecting the same person again books them on the revised need only.
    propose(line_id, person)
    assert confirm(path)["status"] == "confirmed"
    assert bookings(path) == [(person, "2027-03-01", "2027-03-05", 0.5, "confirmed")]
    done = review(path)
    assert done["lines"][0]["outdated_bookings"] is False
    assert done["staffing"]["state"] == "fully_staffed"
    assert done["staffing"]["covered_fte_days"] == done["staffing"]["demand_fte_days"] == 2.5


def test_the_booked_person_can_be_selected_again_on_shorter_dates(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    change_plan(path, line_id, end_date="2027-03-05")
    post(manager, f"/lines/{line_id}/unstage")
    propose(line_id, person)
    assert confirm(path)["status"] == "confirmed"
    assert bookings(path) == [(person, "2027-03-01", "2027-03-05", 1.0, "confirmed")]


def test_confirming_without_a_draft_releases_bookings_on_the_old_dates(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    change_plan(path, line_id, start_date="2027-03-15", end_date="2027-03-26")
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "proposed"
    assert bookings(path) == [(person, "2027-03-01", "2027-03-12", 1.0, "confirmed")]

    assert confirm(path)["status"] == "ready_to_staff"
    reopened = review(path)
    assert reopened["lines"][0]["assignments"] == []
    assert reopened["staffing"]["state"] == "not_staffed"
    assert reopened["staffing"]["demand_fte_days"] == 10
    queue = manager.get("/api/requests?queue=to_staff").json()["requests"]
    assert reopened["request_id"] in [row["request_id"] for row in queue]
    released = database.execute(
        "SELECT status FROM assignments WHERE line_id=%s AND person_id=%s", (line_id, person)
    ).fetchall()
    assert set(released) == {("released",)}


def test_removing_the_draft_of_an_extended_need_keeps_the_fitting_booking(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    change_plan(path, line_id, end_date="2027-03-19")
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "confirmed"
    kept = review(path)
    assert bookings(path) == [(person, "2027-03-01", "2027-03-12", 1.0, "confirmed")]
    assert kept["lines"][0]["outdated_bookings"] is False
    assert kept["staffing"]["state"] == "partially_staffed"
    assert kept["lines"][0]["uncovered"] == [
        {"start_date": "2027-03-15", "end_date": "2027-03-19", "fte": 1.0}
    ]


def test_removing_the_draft_of_a_moved_need_keeps_the_review_open(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    draft = post(lead, path + "/plan-change", {"line_id": line_id, "remote_ok": True})
    # Only free text can change the region: save the edit the model would have drafted.
    database.execute(
        """UPDATE proposals SET payload = jsonb_set(payload, '{diff,0}', payload #> '{diff,0}'
               || '{"field":"region_code","before":"FR","after":"DACH"}') WHERE proposal_id=%s""",
        (draft["proposal_id"],),
    )
    assert post(lead, f"/proposals/{draft['proposal_id']}/apply")["status"] == "proposed"

    # Dates and volume still match, but the person booked is based in France.
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "proposed"
    assert review(path)["lines"][0]["outdated_bookings"] is True

    # Selecting somebody in the new region releases the old booking and closes the review.
    replacement = free_person(line_id, excluding=person)
    propose(line_id, replacement)
    assert confirm(path)["status"] == "confirmed"
    assert bookings(path) == [(replacement, "2027-03-01", "2027-03-12", 1.0, "confirmed")]
    assert review(path)["lines"][0]["outdated_bookings"] is False


def test_removing_the_draft_of_a_merged_seat_keeps_the_review_open(database: Connection):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    # Two people hold two half-time seats.
    second = free_person(line_id, excluding=person)
    database.execute("UPDATE request_lines SET headcount=2, fte=0.5 WHERE line_id=%s", (line_id,))
    database.execute("UPDATE assignments SET fte=0.5 WHERE line_id=%s", (line_id,))
    database.execute(
        """INSERT INTO assignments (line_id, person_id, start_date, end_date, fte, status)
           VALUES (%s, %s, '2027-03-01', '2027-03-12', 0.5, 'confirmed')""",
        (line_id, second),
    )
    assert review(path)["lines"][0]["outdated_bookings"] is False

    # One full-time seat has the same dates and volume, but is for one person.
    assert change_plan(path, line_id, headcount=1, fte=1)["status"] == "proposed"
    assert post(manager, f"/lines/{line_id}/unstage")["status"] == "proposed"
    assert review(path)["lines"][0]["outdated_bookings"] is True


@pytest.mark.parametrize("seats", [(1, 2), (3, 2)])
def test_changing_the_open_seats_keeps_the_person_already_booked(database: Connection, seats):
    path, line_id, person = booked_request("2027-03-01", "2027-03-12")
    before, after = seats
    database.execute("UPDATE request_lines SET headcount=%s WHERE line_id=%s", (before, line_id))
    change_plan(path, line_id, headcount=after)
    post(manager, f"/lines/{line_id}/unstage")
    kept = review(path)
    assert kept["status"] == "confirmed"
    assert bookings(path) == [(person, "2027-03-01", "2027-03-12", 1.0, "confirmed")]
    assert kept["lines"][0]["outdated_bookings"] is False


def half_covered_request(database: Connection) -> tuple[str, int, int]:
    """Book one person on the second week only of a two-week need.

    Args:
        database: Connection used to shorten the confirmed booking.

    Returns:
        The request path relative to /api, the line id and the booked person id.
    """
    path, line_id, person = booked_request("2027-03-15", "2027-03-26")
    database.execute(
        "UPDATE assignments SET start_date='2027-03-22' WHERE line_id=%s AND status='confirmed'",
        (line_id,),
    )
    assert review(path)["lines"][0]["uncovered"] == [
        {"start_date": "2027-03-15", "end_date": "2027-03-19", "fte": 1.0}
    ]
    return path, line_id, person


def test_cutting_the_only_covered_week_reaches_the_manager_and_frees_it(database: Connection):
    path, line_id, person = half_covered_request(database)
    assert change_plan(path, line_id, end_date="2027-03-19")["status"] == "proposed"
    pending = review(path)
    assert pending["lines"][0]["outdated_bookings"] is True
    assert bookings(path) == [(person, "2027-03-22", "2027-03-26", 1.0, "confirmed")]
    assert pending["confirmation_coverage"]["remaining_fte_days"] == 5

    # Nobody is selected: confirming frees the removed week and leaves the first one open.
    assert confirm(path)["status"] == "ready_to_staff"
    reopened = review(path)
    assert reopened["lines"][0]["assignments"] == []
    assert reopened["lines"][0]["uncovered"] == [
        {"start_date": "2027-03-15", "end_date": "2027-03-19", "fte": 1.0}
    ]


def test_cutting_the_only_covered_week_can_be_staffed_with_someone_else(database: Connection):
    path, line_id, person = half_covered_request(database)
    change_plan(path, line_id, end_date="2027-03-19")
    replacement = free_person(line_id, excluding=person)
    propose(line_id, replacement)
    assert confirm(path)["status"] == "confirmed"
    assert bookings(path) == [(replacement, "2027-03-15", "2027-03-19", 1.0, "confirmed")]
    assert review(path)["staffing"]["state"] == "fully_staffed"
