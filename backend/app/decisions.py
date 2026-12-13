"""Consume a preview once and recheck the complete team before commitment."""

from fastapi import HTTPException
from psycopg import Connection

from app import access, flow, planning, suggestions
from app.api import schemas as s


def decide(
    conn: Connection, proposal_id: int, user_id: int, apply: bool, option_key: str | None = None
) -> s.ProposalOutcome:
    """Apply or reject a pending proposal once, locking the request before the proposal.

    Args:
        conn: Transaction that locks the request and records the decision.
        proposal_id: Saved preview under review.
        user_id: User who generated the preview.
        apply: Apply the reviewed changes if true, otherwise discard the preview.
        option_key: Selected team key for a choice between staffing options.

    Returns:
        The decision and the resulting request status.

    Raises:
        HTTPException: If the user cannot review the proposal, it is no longer
            pending, or the selected changes cannot be applied to the current request.
    """
    row = conn.execute(
        "SELECT request_id,kind FROM proposals WHERE proposal_id=%s AND user_id=%s",
        (proposal_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Proposal not found.")
    request_id, kind = row
    role = "account_lead" if kind == "plan" else "staffing_manager"
    access.request_role(conn, user_id, request_id, role)
    status = flow.lock_request(conn, request_id)
    row = conn.execute(
        """SELECT payload,event_id FROM proposals WHERE proposal_id=%s
           AND status='pending' FOR UPDATE""",
        (proposal_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "Proposal already reviewed. Refresh this request.")
    payload, version = row
    if apply:
        if flow.version(conn, request_id) != version:
            raise HTTPException(409, "Request changed. Refresh and generate a new proposal.")
        if kind == "plan":
            status = planning.change_plan(conn, request_id, user_id, payload)
        else:
            propose_team(conn, request_id, user_id, kind, payload, option_key)
            status = "proposed"
    outcome = "applied" if apply else "rejected"
    conn.execute("UPDATE proposals SET status=%s WHERE proposal_id=%s", (outcome, proposal_id))
    return s.ProposalOutcome(
        proposal_id=proposal_id, outcome=outcome, request_id=request_id, status=status
    )


def propose_team(
    conn: Connection,
    request_id: int,
    user_id: int,
    kind: str,
    payload: dict,
    option_key: str | None,
) -> None:
    """Stage a saved team or conflict fix for a separate confirmation.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request that owns the proposed line.
        user_id: Staffing manager choosing the team.
        kind: Proposal type, either "options" or "fix".
        payload: Server-generated assignments and any remote work preference.
        option_key: Key from the reviewed options. A fix already specifies its team.

    Raises:
        HTTPException: 422 for an unknown option or 409 for an empty or outdated team.
    """
    line_id = payload["line_id"]
    summary = "Proposed a replacement for the conflicting dates"
    diff = []
    if kind == "options":
        option = next((o for o in payload["options"] if o["key"] == option_key), None)
        if option is None:
            raise HTTPException(422, "Select an available staffing option.")
        if not suggestions.is_current(conn, payload):
            raise HTTPException(409, "Availability changed. Generate fresh options.")
        summary = f"Proposed {option['title']}"
        team = option["assignments"]
        if payload.get("include_remote"):
            label = conn.execute(
                """UPDATE request_lines SET remote_ok=true WHERE line_id=%s AND NOT remote_ok
                   RETURNING label""",
                (line_id,),
            ).fetchone()
            if label:
                diff = [
                    s.FieldChange(
                        line_id=line_id,
                        line_label=label[0],
                        field="remote_ok",
                        before="false",
                        after="true",
                    )
                ]
    else:
        team = payload["assignments"]
    planning.stage(conn, line_id, [s.ProposedAssignment.model_validate(a) for a in team])
    conn.execute(
        "UPDATE staffing_requests SET status='proposed' WHERE request_id=%s", (request_id,)
    )
    flow.record(conn, request_id, user_id, "proposed", summary, diff=diff)


def confirm(conn: Connection, request_id: int, user_id: int) -> s.RequestStatusChange:
    """Recheck availability under lock and confirm all proposed lines together.

    Lock people in id order. Under READ COMMITTED, a waiting manager's next
    query sees the bookings committed by the first manager.

    Args:
        conn: Transaction that holds the locks until the bookings are committed.
        request_id: Request whose proposed lines replace their previous bookings.
        user_id: Staffing manager recorded in the request history.

    Returns:
        The request id and confirmed status, even for partial coverage.

    Raises:
        HTTPException: 409 if there is no active proposal, no team or a conflict.
    """
    if flow.lock_request(conn, request_id) != "proposed":
        raise HTTPException(409, "Propose a team before confirming.")
    people = conn.execute(
        """SELECT person_id FROM people WHERE person_id IN (
               SELECT a.person_id FROM assignments a JOIN request_lines USING(line_id)
               WHERE request_id=%s AND a.status='proposed')
           ORDER BY person_id FOR UPDATE""",
        (request_id,),
    ).fetchall()
    if not people:
        raise HTTPException(409, "Choose a staffing option before confirmation.")
    if flow.conflicts(conn, request_id):
        raise HTTPException(409, "The team has conflicts. Refresh and review the affected days.")
    conn.execute(
        """UPDATE assignments SET status='released' WHERE status='confirmed' AND line_id IN
           (SELECT line_id FROM assignments JOIN request_lines USING(line_id)
            WHERE request_id=%s AND status='proposed')""",
        (request_id,),
    )
    conn.execute(
        """UPDATE assignments a SET status='confirmed' FROM request_lines l
           WHERE a.line_id=l.line_id AND l.request_id=%s AND a.status='proposed'""",
        (request_id,),
    )
    conn.execute(
        "UPDATE staffing_requests SET status='confirmed' WHERE request_id=%s", (request_id,)
    )
    flow.record(conn, request_id, user_id, "confirmed", "Confirmed the proposed assignments")
    return s.RequestStatusChange(request_id=request_id, status="confirmed")
