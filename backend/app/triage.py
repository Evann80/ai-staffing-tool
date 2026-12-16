"""Group the open queue by what each request needs next, without calling a model."""

from fastapi import HTTPException
from psycopg import Connection

from app import matching, requests_data
from app.api.schemas import QueueTriage


def _has_full_team(conn: Connection, line_id: int) -> bool:
    """Check that one feasible team covers a line for its whole period.

    Args:
        conn: Open database connection.
        line_id: Complete line to staff.

    Returns:
        Whether the solver finds a team with nothing left open. False when the line
        cannot be matched at all, for example on dates without any working day.
    """
    try:
        return any(team.coverage_pct == 100 for team in matching.options(conn, line_id))
    except HTTPException:
        return False


def triage(conn: Connection) -> QueueTriage:
    """Separate the requests ready to book from those that need a decision.

    Each line is checked on its own, within its region and remote policy. Two lines, or
    two requests, may therefore count on the same person. Selecting a team recomputes the
    lines left open, and confirmation checks every booking again.

    Args:
        conn: Read-only snapshot shared by the queue and the solver.

    Returns:
        Request ids by next step, each in queue order. Proposed teams are left out: they
        already have their own queue. So is an incomplete request whose account lead has
        just replied: the manager reads the reply first.
    """
    lines = dict(
        conn.execute(
            """
            SELECT request_id, array_agg(line_id)
            FROM request_lines JOIN staffing_requests USING (request_id)
            WHERE status = 'ready_to_staff'
            GROUP BY request_id
            """
        )
    )
    result = QueueTriage(full_team=[], trade_off=[], awaiting_lead=[])
    for request in requests_data.list_requests(conn, None, "open").requests:
        replied = request.last_event and request.last_event.type == "question_answered"
        if request.concession_pending or (request.status == "needs_info" and not replied):
            result.awaiting_lead.append(request.request_id)
        elif request.status == "ready_to_staff":
            full = all(_has_full_team(conn, line_id) for line_id in lines[request.request_id])
            (result.full_team if full else result.trade_off).append(request.request_id)
    return result
