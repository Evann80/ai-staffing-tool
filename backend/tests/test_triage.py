"""Check that the queue separates bookable requests from those that need a decision."""

import pytest
from fastapi.testclient import TestClient
from psycopg import Connection

from app.api.main import app
from app.triage import triage


@pytest.fixture
def bookable(conn: Connection) -> tuple[int, int]:
    """Create a one-day workshop that plenty of people in France can cover.

    Args:
        conn: Test transaction containing the seeded people and customers.

    Returns:
        The request id and its only line id.
    """
    request_id = conn.execute(
        """
        INSERT INTO staffing_requests
            (customer_id, engagement_type, requested_by, title, raw_text, status)
        SELECT customer_id, 'pre_sales', account_lead_id, 'Workshop', 'One hour',
               'ready_to_staff'
        FROM customers WHERE name = 'Orvane Energy' RETURNING request_id
        """
    ).fetchone()[0]
    return request_id, add_line(conn, request_id, headcount=1)


def add_line(conn: Connection, request_id: int, headcount: int, day: str = "2027-01-19") -> int:
    """Add a one-hour need for forecasting in France.

    Args:
        conn: Test transaction.
        request_id: Request receiving the line.
        headcount: Seats to fill. 500 exceeds the whole organisation.
        day: The only day of the line.

    Returns:
        The new line id.
    """
    line_id = conn.execute(
        """
        INSERT INTO request_lines
            (request_id, label, headcount, fte, start_date, end_date, region_code)
        VALUES (%s, 'Workshop', %s, 0.125, %s, %s, 'FR') RETURNING line_id
        """,
        (request_id, headcount, day, day),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO line_skills SELECT %s, skill_id, true, 1 FROM skills
           WHERE name = 'Forecasting'""",
        (line_id,),
    )
    return line_id


def test_a_need_the_region_can_cover_is_ready_to_book(conn, bookable):
    assert bookable[0] in triage(conn).full_team


def test_one_uncovered_need_makes_the_whole_request_a_trade_off(conn, bookable):
    add_line(conn, bookable[0], headcount=500)
    result = triage(conn)
    assert bookable[0] in result.trade_off
    assert bookable[0] not in result.full_team


def test_a_need_without_working_days_is_a_trade_off_and_not_an_error(conn, bookable):
    # 23 January 2027 is a Saturday.
    add_line(conn, bookable[0], headcount=1, day="2027-01-23")
    assert bookable[0] in triage(conn).trade_off


def test_a_request_with_missing_details_waits_for_its_account_lead(conn, bookable):
    conn.execute("UPDATE request_lines SET end_date = NULL WHERE line_id = %s", (bookable[1],))
    conn.execute(
        "UPDATE staffing_requests SET status = 'needs_info' WHERE request_id = %s", (bookable[0],)
    )
    assert bookable[0] in triage(conn).awaiting_lead


def test_a_reply_without_the_missing_details_goes_back_to_the_manager(database):
    manager = TestClient(app, headers={"X-User-Id": "1"})
    detail = manager.get("/api/requests/102").json()
    lead = TestClient(app, headers={"X-User-Id": str(detail["account_lead"]["user_id"])})

    def waiting():
        return 102 in manager.get("/api/queue/triage").json()["awaiting_lead"]

    asked = manager.post("/api/requests/102/questions", json={"text": "Which dates?"})
    assert asked.status_code == 200 and waiting()
    note = {"lines": [], "note": "The customer cannot commit to dates yet."}
    assert lead.post("/api/requests/102/answers", json=note).json()["status"] == "needs_info"
    assert not waiting()


def test_each_seeded_request_to_handle_appears_once(conn):
    result = triage(conn)
    sorted_ids = [*result.full_team, *result.trade_off, *result.awaiting_lead]
    expected = conn.execute(
        """SELECT request_id FROM staffing_requests
           WHERE status IN ('ready_to_staff', 'needs_info')"""
    ).fetchall()
    assert sorted(sorted_ids) == sorted(request_id for (request_id,) in expected)
    assert (len(result.full_team), len(result.trade_off), len(result.awaiting_lead)) == (3, 4, 1)


def test_only_staffing_managers_read_the_triage(database):
    sofia = TestClient(app, headers={"X-User-Id": "1"})
    claire = TestClient(app, headers={"X-User-Id": "3"})
    assert sofia.get("/api/queue/triage").status_code == 200
    assert claire.get("/api/queue/triage").status_code == 403
