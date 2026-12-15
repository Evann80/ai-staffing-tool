"""Request history, pending decisions and capacity checks for an entire proposed plan."""

from fastapi import HTTPException
from psycopg import Connection
from psycopg.errors import LockNotAvailable
from psycopg.types.json import Jsonb

from app.api.schemas import SKILL_LEVELS, Conflict, FieldChange, LineSkill, PersonRef


def record(
    conn: Connection,
    request_id: int,
    user_id: int,
    event_type: str,
    summary: str,
    text: str | None = None,
    diff: list | None = None,
) -> None:
    """Append an event with the request status after the action.

    Args:
        conn: Transaction that changed the request.
        request_id: Request whose history and version advance.
        user_id: Account responsible for the action.
        event_type: Action recorded in the activity feed.
        summary: Short description shown in the request history.
        text: Original message, question or reply, when available.
        diff: Field changes with the previous and new values, if any.
    """
    changes = [x.model_dump(mode="json") if hasattr(x, "model_dump") else x for x in diff or []]
    conn.execute(
        """INSERT INTO request_events(request_id, user_id, type, status, summary, text, diff)
           SELECT request_id, %s, %s, status, %s, %s, %s FROM staffing_requests
           WHERE request_id = %s""",
        (user_id, event_type, summary, text, Jsonb(changes), request_id),
    )


def diff_text(value: object) -> str | None:
    """Write one side of a field change the way the history stores it.

    Args:
        value: Value of the field before or after the change.

    Returns:
        None for a missing value, "true" or "false" for a flag, the plain text otherwise.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def skill_changes(
    line_id: int, label: str, before: list[LineSkill], after: list[LineSkill]
) -> list[FieldChange]:
    """Describe each skill added, removed or changed on a line, with the level names.

    Args:
        line_id: Line whose skills change.
        label: Name of that line.
        before: Skills currently requested.
        after: Skills requested after the change.

    Returns:
        One change per skill, for example "Forecasting level" from "Expert" to "Advanced".
    """

    def describe(skill: LineSkill | None) -> str | None:
        if skill is None:
            return None
        return SKILL_LEVELS[skill.min_level] + ("" if skill.required else " (preferred)")

    old = {skill.skill_id: skill for skill in before}
    new = {skill.skill_id: skill for skill in after}
    return [
        FieldChange(
            line_id=line_id,
            line_label=label,
            field=f"{skill.name} level",
            before=describe(old.get(skill_id)),
            after=describe(new.get(skill_id)),
        )
        for skill_id, skill in {**old, **new}.items()
        if old.get(skill_id) != new.get(skill_id)
    ]


def version(conn: Connection, request_id: int) -> int | None:
    """Capture the request version before preparing a proposal.

    Args:
        conn: Connection used to read the event history.
        request_id: Request being reviewed.

    Returns:
        The latest event id, or None if the request has no history.
    """
    return conn.execute(
        "SELECT max(event_id) FROM request_events WHERE request_id=%s", (request_id,)
    ).fetchone()[0]


def save(
    conn: Connection, request_id: int, user_id: int, kind: str, payload: dict, event_id: int | None
) -> int:
    """Store a pending preview without reserving capacity.

    Args:
        conn: Transaction saving the preview.
        request_id: Request the proposal would change.
        user_id: Account allowed to review this proposal. For a concession, the
            staffing manager who sent it. The customer's account lead decides.
        kind: Plan change, staffing options, conflict fix or concession.
        payload: Exact changes or team choices to retrieve at approval.
        event_id: Request version before drafting, used to reject stale approvals.

    Returns:
        The proposal id used to apply or reject the preview.
    """
    return conn.execute(
        """INSERT INTO proposals(request_id,user_id,kind,payload,event_id)
           VALUES (%s,%s,%s,%s,%s) RETURNING proposal_id""",
        (request_id, user_id, kind, Jsonb(payload), event_id),
    ).fetchone()[0]


def lock_request(conn: Connection, request_id: int, *, wait: bool = True) -> str:
    """Lock an active request for the rest of the transaction.

    Args:
        conn: Transaction that will make the change.
        request_id: Request to lock before checking its status.
        wait: Allow a busy request to finish, or reject an overlapping retry immediately.

    Returns:
        The status observed after acquiring the lock.

    Raises:
        HTTPException: 409 if the request is missing, cancelled or busy in nonblocking mode.
    """
    query = "SELECT status FROM staffing_requests WHERE request_id=%s FOR UPDATE"
    if not wait:
        query += " NOWAIT"
    try:
        row = conn.execute(query, (request_id,)).fetchone()
    except LockNotAvailable as exc:
        raise HTTPException(409, "This request is busy. Refresh and try again.") from exc
    if not row or row[0] == "cancelled":
        raise HTTPException(409, "This request is no longer active.")
    return row[0]


def conflicts(conn: Connection, request_id: int) -> list[Conflict]:
    """Check proposed bookings against leave, holidays and projected daily capacity.

    A staged line replaces its confirmed assignments at confirmation. Other requests
    still see its original commitments until that transaction succeeds.

    Args:
        conn: Connection used to read bookings and calendars.
        request_id: Request whose proposed lines are evaluated together.

    Returns:
        Conflicts grouped by assignment, cause and consecutive customer working
        days. An overload also identifies the largest competing booking.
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
