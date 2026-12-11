"""Permissions and projected bookings."""

import pytest
from fastapi import HTTPException

from app.access import request_role
from app.flow import conflicts, record, version


def test_history_and_ownership(conn):
    rid = conn.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    with pytest.raises(HTTPException) as error:
        request_role(conn, 3, rid, "account_lead")
    assert error.value.status_code == 404
    assert request_role(conn, 6, rid, "account_lead") == "account_lead"
    before = version(conn, rid)
    record(conn, rid, 6, "question_answered", "Updated scope")
    assert version(conn, rid) > before


def test_two_more_weeks_conflict_only_for_oliver(conn):
    rid = conn.execute(
        "SELECT request_id FROM staffing_requests WHERE title LIKE 'Corwen%'"
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO assignments(line_id,person_id,start_date,end_date,fte,status)
           SELECT line_id,person_id,a.start_date,a.end_date+14,a.fte,'proposed'
           FROM assignments a JOIN request_lines USING(line_id) WHERE request_id=%s""",
        (rid,),
    )
    [overlap] = conflicts(conn, rid)
    assert overlap.person.full_name == "Oliver Whitfield"
    assert str(overlap.start_date) == "2027-01-25"
    assert str(overlap.end_date) == "2027-02-05"
