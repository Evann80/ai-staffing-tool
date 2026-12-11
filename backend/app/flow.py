"""Request history, pending decisions and capacity checks for an entire proposed plan."""

from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

from app.api.schemas import Conflict, PersonRef


def record(
    conn: Connection,
    request_id: int,
    user_id: int,
    event_type: str,
    summary: str,
    text: str | None = None,
    diff: list | None = None,
) -> None:
    """Save an action with its resulting status in the same transaction as the write."""
    changes = [x.model_dump(mode="json") if hasattr(x, "model_dump") else x for x in diff or []]
    conn.execute(
        """INSERT INTO request_events(request_id, user_id, type, status, summary, text, diff)
           SELECT request_id, %s, %s, status, %s, %s, %s FROM staffing_requests
           WHERE request_id = %s""",
        (user_id, event_type, summary, text, Jsonb(changes), request_id),
    )


def version(conn: Connection, request_id: int) -> int | None:
    """Identify the last change observed before a potentially slow model call."""
    return conn.execute(
        "SELECT max(event_id) FROM request_events WHERE request_id=%s", (request_id,)
    ).fetchone()[0]


def save(
    conn: Connection, request_id: int, user_id: int, kind: str, payload: dict, event_id: int | None
) -> int:
    """Store a preview without reserving any capacity."""
    return conn.execute(
        """INSERT INTO proposals(request_id,user_id,kind,payload,event_id)
           VALUES (%s,%s,%s,%s,%s) RETURNING proposal_id""",
        (request_id, user_id, kind, Jsonb(payload), event_id),
    ).fetchone()[0]


def lock_request(conn: Connection, request_id: int) -> str:
    """Serialize competing actions and reject edits after cancellation."""
    row = conn.execute(
        "SELECT status FROM staffing_requests WHERE request_id=%s FOR UPDATE", (request_id,)
    ).fetchone()
    if not row or row[0] == "cancelled":
        raise HTTPException(409, "This request is no longer active.")
    return row[0]


def conflicts(conn: Connection, request_id: int) -> list[Conflict]:
    """Check proposed bookings against leave, holidays and projected daily capacity.

    A staged line replaces its confirmed assignments at confirmation. Other requests
    still see its original commitments until that transaction succeeds.
    """
    days = conn.execute(
        """
        WITH staged AS (
            SELECT a.*, l.request_id, c.country_code AS customer_country
            FROM assignments a
            JOIN request_lines l USING(line_id)
            JOIN staffing_requests r USING(request_id)
            JOIN customers c USING(customer_id)
            WHERE l.request_id=%s AND a.status='proposed'
        ), projected AS (
            SELECT a.*, l.request_id, l.label, r.title FROM assignments a
            JOIN request_lines l USING(line_id)
            JOIN staffing_requests r USING(request_id)
            WHERE (a.status='confirmed' AND NOT EXISTS
                  (SELECT FROM staged s WHERE s.line_id=a.line_id))
               OR a.assignment_id IN (SELECT assignment_id FROM staged)
        ), checked AS (
            SELECT s.assignment_id, p.person_id, p.full_name, p.city, d.day,
                   row_number() OVER (PARTITION BY s.assignment_id ORDER BY d.day) AS seq,
                   other.request_id, other.title, other.label,
                   CASE
                     WHEN EXISTS (SELECT FROM time_off t WHERE t.person_id=p.person_id
                                  AND d.day BETWEEN t.start_date AND t.end_date) THEN 'Time off'
                     WHEN EXISTS (SELECT FROM holidays h WHERE h.country_code=p.country_code
                                  AND h.day=d.day) THEN 'Public holiday'
                     WHEN s.fte+coalesce(other.load,0)>p.capacity_fte THEN 'Over capacity'
                   END AS reason
            FROM staged s JOIN people p USING(person_id)
            JOIN calendar d ON d.is_weekday AND d.day BETWEEN s.start_date AND s.end_date
            LEFT JOIN LATERAL (
                SELECT sum(b.fte) OVER () AS load, b.request_id,b.title,b.label
                FROM projected b WHERE b.person_id=s.person_id
                  AND b.assignment_id<>s.assignment_id AND d.day BETWEEN b.start_date AND b.end_date
                ORDER BY b.fte DESC,b.assignment_id LIMIT 1
            ) other ON true
            WHERE NOT EXISTS (SELECT FROM holidays h WHERE h.country_code=s.customer_country
                              AND h.day=d.day)
        )
        SELECT * FROM checked WHERE reason IS NOT NULL ORDER BY assignment_id,day
        """,
        (request_id,),
    ).fetchall()
    result = []
    previous = None
    for assignment, person, name, city, day, seq, other, title, label, reason in days:
        if reason != "Over capacity":
            other = None
        if previous == (assignment, seq - 1, reason, other):
            result[-1].end_date = day
        else:
            result.append(
                Conflict(
                    assignment_id=assignment,
                    person=PersonRef(person_id=person, full_name=name, city=city),
                    start_date=day,
                    end_date=day,
                    conflicting_request_id=other,
                    conflicting_request_title=title if other else reason,
                    conflicting_line_label=label if other else reason,
                )
            )
        previous = (assignment, seq, reason, other)
    return result
