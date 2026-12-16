"""Consume a preview once and recheck the complete team before commitment."""

from fastapi import HTTPException
from psycopg import Connection

from app import access, concessions, flow, matching, planning, requests_data, suggestions
from app.api import schemas as s
from app.matching import person_fit
from app.request_coverage import outdated_lines


def decide(
    conn: Connection,
    proposal_id: int,
    user_id: int,
    apply: bool,
    option_key: str | None = None,
    condition_confirmed: bool = False,
    reason: str | None = None,
) -> s.ProposalOutcome:
    """Apply or reject a pending proposal once, locking the request before the proposal.

    Args:
        conn: Transaction that locks the request and records the decision.
        proposal_id: Saved preview under review.
        user_id: User who generated the preview, or the customer's account lead
            for a concession sent by a staffing manager.
        apply: Apply the reviewed changes if true, otherwise discard the preview.
        option_key: Selected team key for a choice between staffing options.
        condition_confirmed: Explicit confirmation of a concession's customer condition.
        reason: Why the account lead declines a concession, if they said so.

    Returns:
        The decision and the resulting request status.

    Raises:
        HTTPException: If the user cannot review the proposal, it is no longer
            pending, or the selected changes cannot be applied to the current request.
    """
    row = conn.execute(
        "SELECT request_id,kind,user_id FROM proposals WHERE proposal_id=%s", (proposal_id,)
    ).fetchone()
    # A concession is decided by the customer's account lead, not by its author.
    if not row or (row[1] != "concession" and row[2] != user_id):
        raise HTTPException(404, "Proposal not found.")
    request_id, kind, _ = row
    role = "account_lead" if kind in {"plan", "concession"} else "staffing_manager"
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
        elif kind == "concession":
            concessions.accept(conn, request_id, user_id, proposal_id, payload, condition_confirmed)
        else:
            if status not in {"ready_to_staff", "proposed", "confirmed"}:
                raise HTTPException(
                    409, "Complete the outstanding information before proposing a team."
                )
            propose_team(conn, request_id, user_id, kind, payload, option_key)
            status = "proposed"
    elif kind == "concession":
        concessions.decline(conn, request_id, user_id, proposal_id, payload, reason)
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
    if kind == "fix":
        with suggestions.fix_snapshot() as snapshot:
            if not suggestions.fix_is_current(snapshot, request_id, payload):
                raise HTTPException(
                    409, "This fix is no longer available. Review the current conflict."
                )
    line_id = payload["line_id"]
    summary = "Proposed a replacement for the conflicting dates"
    if kind == "options":
        option = next((o for o in payload["options"] if o["key"] == option_key), None)
        if option is None:
            raise HTTPException(422, "Select an available staffing option.")
        if not suggestions.is_current(conn, payload):
            raise HTTPException(409, "Availability changed. Generate fresh options.")
        summary = f"Proposed {option['title']}"
        team = option["assignments"]
    else:
        team = payload["assignments"]
    _stage(
        conn,
        request_id,
        user_id,
        line_id,
        [s.ProposedAssignment.model_validate(a) for a in team],
        summary,
        payload.get("include_remote", False),
    )


def propose_person(
    conn: Connection, line_id: int, person_id: int, user_id: int, review: s.ProposePersonIn
) -> s.RequestStatusChange:
    """Recheck a named person under the request lock before proposing a single-seat schedule.

    Args:
        conn: Transaction that owns the request lock.
        line_id: Line checked by the manager.
        person_id: Selected person.
        user_id: Staffing manager making the proposal.
        review: Request version and remote preference from the check.

    Returns:
        The proposed status. Confirmation still checks the entire request.

    Raises:
        HTTPException: For missing data, a stale review or any eligibility blocker.
    """
    row = conn.execute(
        "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    request_id = row[0]
    flow.lock_request(conn, request_id)
    fit = person_fit(conn, line_id, person_id, review.include_remote)
    if fit.event_id != review.event_id:
        raise HTTPException(409, "Request changed. Refresh and check this person again.")
    if fit.assignment is None:
        raise HTTPException(409, " ".join(fit.blockers))
    summary = f"Proposed {fit.assignment.full_name}"
    if fit.replaces == [fit.assignment.full_name]:
        summary += " for the full period"
    elif fit.replaces:
        summary += f" in place of {', '.join(fit.replaces)}"
    _stage(conn, request_id, user_id, line_id, [fit.assignment], summary, fit.enable_remote)
    return s.RequestStatusChange(request_id=request_id, status="proposed")


def stage_manual(
    conn: Connection, line_id: int, user_id: int, body: s.ManualStageIn
) -> s.RequestStatusChange:
    """Validate and stage a manually composed team under the request lock.

    Args:
        conn: Transaction that owns the request lock.
        line_id: Complete line to stage the custom team on.
        user_id: Staffing manager composing the team.
        body: Reviewed request version, remote confirmation and manual slots.

    Returns:
        The request id and proposed status. Confirmed bookings stay intact until confirmation.

    Raises:
        HTTPException: 404 for unknown line/person, 409 for stale version, wrong status,
            missing mandatory level or capacity/region conflict, 422 for invalid dates,
            FTE or headcount.
    """
    row = conn.execute(
        "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    request_id = row[0]
    status = flow.lock_request(conn, request_id)
    if status not in {"ready_to_staff", "proposed", "confirmed"}:
        raise HTTPException(409, "Complete the outstanding information before proposing a team.")
    if flow.version(conn, request_id) != body.event_id:
        raise HTTPException(409, "Request changed. Refresh and review the manual team again.")
    team, enable_remote = matching.validate_manual_team(
        conn, line_id, body.assignments, body.include_remote
    )
    names = list(dict.fromkeys(a.full_name for a in team))
    summary = f"Manually composed team: {', '.join(names)}"
    _stage(conn, request_id, user_id, line_id, team, summary, enable_remote)
    return s.RequestStatusChange(request_id=request_id, status="proposed")


def replace_conflict(
    conn: Connection, request_id: int, user_id: int, body: s.ConflictReplaceIn
) -> s.RequestStatusChange:
    """Stage a manager-chosen replacement for one conflicting date window under lock.

    Args:
        conn: Transaction that owns the request lock.
        request_id: Request under review with at least one scheduling conflict.
        user_id: Staffing manager selecting the replacement.
        body: Reviewed request version, conflicting window and chosen replacement.

    Returns:
        The proposed status. Confirmation still checks the entire request.

    Raises:
        HTTPException: 409 for a stale review, inactive request or ineligible candidate.
    """
    if flow.lock_request(conn, request_id) != "proposed":
        raise HTTPException(409, "No proposed schedule is awaiting conflict review.")
    if flow.version(conn, request_id) != body.event_id:
        raise HTTPException(409, "Request changed. Refresh and review the conflict again.")
    request = requests_data.detail(conn, request_id)
    line_id, team, replaced, replacement, enable_remote = planning.replace_conflict(
        conn,
        request,
        body.assignment_id,
        body.start_date,
        body.end_date,
        body.person_id,
        body.include_remote,
    )
    summary = (
        f"Proposed {replacement.full_name} in place of {replaced.full_name} "
        f"for {body.start_date} to {body.end_date}"
    )
    _stage(conn, request_id, user_id, line_id, team, summary, enable_remote)
    return s.RequestStatusChange(request_id=request_id, status="proposed")


def unstage_line(conn: Connection, line_id: int, user_id: int) -> s.RequestStatusChange:
    """Remove unconfirmed draft assignments on one need and restore what they changed.

    Args:
        conn: Transaction that owns the request lock.
        line_id: Need whose proposed assignments should be cleared.
        user_id: Staffing manager discarding the draft on this need.

    Returns:
        The request id and its updated status after removing the draft. The request
        stays "proposed" while another draft or outdated bookings await confirmation.

    Raises:
        HTTPException: 404 if the line does not exist, 409 if no draft exists on the need.
    """
    row = conn.execute(
        "SELECT request_id, label FROM request_lines WHERE line_id=%s", (line_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    request_id, label = row
    status = flow.lock_request(conn, request_id)
    if status != "proposed":
        raise HTTPException(409, "No draft selection to remove.")
    removed = conn.execute(
        "DELETE FROM assignments WHERE line_id=%s AND status='proposed' RETURNING assignment_id",
        (line_id,),
    ).fetchall()
    if not removed:
        raise HTTPException(409, "No draft selection to remove on this need.")
    diff = planning.restore_on_site(conn, [line_id])
    has_proposed = (
        conn.execute(
            """SELECT 1 FROM assignments a
               JOIN request_lines l USING (line_id)
               WHERE l.request_id=%s AND a.status='proposed' LIMIT 1""",
            (request_id,),
        ).fetchone()
        is not None
    )
    # Bookings that no longer fit a revised need keep the review open until confirmation.
    if has_proposed or outdated_lines(conn, [request_id]):
        next_status = "proposed"
    else:
        next_status = _status_after_review(conn, request_id)
    event_type = "proposed" if next_status == "proposed" else "status_changed"
    summary = f"Removed draft selection for {label}"
    flow.record(conn, request_id, user_id, event_type, summary, diff=diff)
    return s.RequestStatusChange(request_id=request_id, status=next_status)


def _status_after_review(conn: Connection, request_id: int) -> str:
    """Store and return the status of a request that has no review left to finish.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request without proposed or outdated bookings.

    Returns:
        "confirmed" if somebody is booked. Otherwise "needs_info" if a line
        lacks a required field, or "ready_to_staff".
    """
    has_confirmed = (
        conn.execute(
            """SELECT 1 FROM assignments a
               JOIN request_lines l USING (line_id)
               WHERE l.request_id=%s AND a.status='confirmed' LIMIT 1""",
            (request_id,),
        ).fetchone()
        is not None
    )
    if has_confirmed:
        status = "confirmed"
    else:
        detail = requests_data.detail(conn, request_id)
        has_missing = any(line.missing_fields for line in detail.lines)
        status = "needs_info" if has_missing else "ready_to_staff"
    conn.execute("UPDATE staffing_requests SET status=%s WHERE request_id=%s", (status, request_id))
    return status


def _stage(
    conn: Connection,
    request_id: int,
    user_id: int,
    line_id: int,
    team: list[s.ProposedAssignment],
    summary: str,
    enable_remote: bool,
) -> None:
    """Record a team and any remote work change for a separate confirmation.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request receiving the proposal.
        user_id: Staffing manager choosing the team.
        line_id: Line to stage.
        team: Assignments computed by the server.
        summary: History entry for this decision.
        enable_remote: Whether the manager agreed to allow other regions.
    """
    diff = []
    if enable_remote:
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
    planning.stage(conn, line_id, team)
    conn.execute(
        "UPDATE staffing_requests SET status='proposed' WHERE request_id=%s", (request_id,)
    )
    flow.record(conn, request_id, user_id, "proposed", summary, diff=diff)


def confirm(
    conn: Connection, request_id: int, user_id: int, event_id: int
) -> s.RequestStatusChange:
    """Recheck the review and availability under lock before closing it on every line.

    A line under review has a proposed team or outdated bookings. Its confirmed
    bookings are released and its proposed team, which may be empty, takes their place.

    Lock people in id order. Under READ COMMITTED, a waiting manager's next
    query sees the bookings committed by the first manager.

    Args:
        conn: Transaction that holds the locks until the bookings are committed.
        request_id: Request whose lines under review replace their previous bookings.
        user_id: Staffing manager recorded in the request history.
        event_id: Request version displayed when the manager reviewed the team.

    Returns:
        The request id and its status: "confirmed" if somebody is booked, even for
        partial coverage, otherwise "ready_to_staff" or "needs_info".

    Raises:
        HTTPException: 409 for a stale review, a request with nothing to confirm
            or a conflict.
    """
    if flow.lock_request(conn, request_id) != "proposed":
        raise HTTPException(409, "Propose a team before confirming.")
    if flow.version(conn, request_id) != event_id:
        raise HTTPException(409, "Request changed. Review the updated team before confirming.")
    people = conn.execute(
        """SELECT person_id FROM people WHERE person_id IN (
               SELECT a.person_id FROM assignments a JOIN request_lines USING(line_id)
               WHERE request_id=%s AND a.status='proposed')
           ORDER BY person_id FOR UPDATE""",
        (request_id,),
    ).fetchall()
    outdated = list(outdated_lines(conn, [request_id]))
    if not people and not outdated:
        raise HTTPException(409, "Choose a staffing option before confirmation.")
    if flow.conflicts(conn, request_id):
        raise HTTPException(409, "The team has conflicts. Refresh and review the affected days.")
    conn.execute(
        """UPDATE assignments SET status='released' WHERE status='confirmed' AND (
               line_id = ANY(%s) OR line_id IN (
                   SELECT line_id FROM assignments JOIN request_lines USING(line_id)
                   WHERE request_id=%s AND status='proposed'))""",
        (outdated, request_id),
    )
    conn.execute(
        """UPDATE assignments a SET status='confirmed' FROM request_lines l
           WHERE a.line_id=l.line_id AND l.request_id=%s AND a.status='proposed'""",
        (request_id,),
    )
    status = _status_after_review(conn, request_id)
    summary = (
        "Confirmed the proposed assignments"
        if people
        else "Released the bookings that no longer fit the need"
    )
    flow.record(conn, request_id, user_id, "confirmed", summary)
    return s.RequestStatusChange(request_id=request_id, status=status)
