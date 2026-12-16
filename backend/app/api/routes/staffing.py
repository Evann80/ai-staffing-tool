"""Staffing manager workspace and human proposal review."""

from datetime import date

from fastapi import APIRouter, BackgroundTasks, HTTPException

from app import (
    access,
    concessions,
    db,
    decisions,
    flow,
    matching,
    planning,
    requests_data,
    suggestions,
)
from app.ai.explore import explore_line
from app.ai.questions import draft_question as word_question
from app.api import schemas as s
from app.api.identity import UserId

router = APIRouter(tags=["staffing"])


@router.get("/lines/{line_id}/candidates")
def list_candidates(
    line_id: int,
    user_id: UserId,
    include_remote: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> s.CandidateList:
    """Rank qualified people by fit and availability for a request line.

    Args:
        line_id: Line whose existing bookings can be replaced.
        user_id: Staffing manager reviewing candidates.
        include_remote: Include other regions even if the line requires on-site work.
        start: First day to inspect, defaulting to the line's start.
        end: Last day to inspect, defaulting to the line's end.

    Returns:
        Ranked profiles with availability and the count hidden by the region filter.

    Raises:
        HTTPException: If access is denied or the line or date range cannot be matched.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        return matching.candidates(conn, line_id, include_remote, start, end)


@router.get("/lines/{line_id}/options")
def get_staffing_options(line_id: int, user_id: UserId) -> s.StaffingOptions | None:
    """Check saved teams against current availability without calling Mistral.

    Args:
        line_id: Need selected in the staffing workspace.
        user_id: Manager reviewing the suggestions.

    Returns:
        Latest options for the current request version, or null if none exist.

    Raises:
        HTTPException: If the caller is not a staffing manager.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        return suggestions.latest(conn, line_id, user_id)


@router.post("/lines/{line_id}/options")
def draft_staffing_options(
    line_id: int, user_id: UserId, include_remote: bool = False, recommend: bool = True
) -> s.StaffingOptions:
    """Save feasible teams for review, with an optional recommendation from Mistral.

    When the line's own policy yields no team, the preview carries the alternatives a
    manager can put to the account lead instead, with Mistral's advice when asked.

    Args:
        line_id: Line to staff over its full period.
        user_id: Staffing manager who will review the options.
        include_remote: Allow other regions. Applying this choice enables remote work.
        recommend: Ask Mistral to compare the teams using their profile excerpts.

    Returns:
        A proposal id and up to three options, including partial coverage, or the
        alternatives. Everything calculated remains available if the model fails.

    Raises:
        HTTPException: If access is denied, the line is ineligible or neither a team
            nor an alternative is available.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        row = conn.execute(
            "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Line not found.")
        rid = row[0]
        version = flow.version(conn, rid)
        request = requests_data.detail(conn, rid)
        if request.status not in {"ready_to_staff", "proposed", "confirmed"}:
            raise HTTPException(
                409, "Complete the outstanding information before proposing a team."
            )
        payload = suggestions.build(conn, request, line_id, include_remote, recommend)
        alternatives = payload["alternatives"]
        if not payload["options"] and not (alternatives and alternatives["variants"]):
            # Say why no alternative is offered when that is what the manager can act on.
            reason = alternatives["blocker"] if alternatives else None
            if reason not in {concessions.NOT_OPEN, concessions.NOTHING_HELPS}:
                reason = "No available candidates. Review the dates, region or skills."
            raise HTTPException(409, reason)
        if recommend and not suggestions.is_current(conn, payload):
            raise HTTPException(409, "Availability changed. Generate fresh options.")
        pid = flow.save(conn, rid, user_id, "options", payload, version)
        return s.StaffingOptions(proposal_id=pid, **payload)


@router.post("/lines/{line_id}/concessions")
def send_concession(
    line_id: int, body: s.SendConcessionIn, user_id: UserId
) -> s.RequestStatusChange:
    """Send one lowered level or one split to the customer's account lead for a decision.

    The line and its bookings stay unchanged until the account lead accepts.

    Args:
        line_id: Line nobody can staff as requested.
        body: Chosen variant, reviewed request version, risk, optional condition and quotes.
        user_id: Staffing manager sending the concession.

    Returns:
        The request id and its unchanged status.

    Raises:
        HTTPException: If access is denied, the request changed, the variant is no
            longer available or a quote does not match the cited profile.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        return concessions.send(conn, line_id, user_id, body)


@router.post("/lines/{line_id}/explore")
def explore_trade_offs(line_id: int, body: s.ExploreLineIn, user_id: UserId) -> s.ExploreLineOut:
    """Compare ways to staff a hard line with read-only simulations chosen by Mistral.

    The simulations run the staffing solver on a read-only snapshot with one constraint
    relaxed: region, dates, one skill level or a shared seat. They are bound to this
    line. Nothing is saved or reserved, and the levers returned only point to the
    existing flows a manager approves.

    Args:
        line_id: Complete line the manager is trying to staff.
        body: Short conversation held by the front end, ending with the question.
        user_id: Staffing manager exploring the trade-offs.

    Returns:
        The answer, the simulations that ran and the levers they support.

    Raises:
        HTTPException: 403 for other roles, 404 for an unknown line, 409 if the line
            is incomplete, 422 if it cannot be matched or the conversation is invalid,
            503 without a Mistral key and 502 or 504 if the model fails.
    """
    with db.connect(snapshot=True) as conn:
        access.require_role(conn, user_id, "staffing_manager")
        row = conn.execute(
            "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "Line not found.")
        request = requests_data.detail(conn, row[0])
        line = next(line for line in request.lines if line.line_id == line_id)
        if line.missing_fields:
            raise HTTPException(409, "Complete the request line before exploring trade-offs.")
        return explore_line(conn, request, line, body)


@router.post("/lines/{line_id}/unstage")
def unstage_line(tasks: BackgroundTasks, line_id: int, user_id: UserId) -> s.RequestStatusChange:
    """Clear unconfirmed draft assignments on one need without touching confirmed bookings.

    Args:
        tasks: Refresh previews for newly open needs after clearing the draft.
        line_id: Need whose draft selection should be removed.
        user_id: Staffing manager discarding the draft.

    Returns:
        The request id and its updated status (proposed, confirmed, ready_to_staff or needs_info).

    Raises:
        HTTPException: If access is denied, the line is missing or no draft exists on that line.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        result = decisions.unstage_line(conn, line_id, user_id)
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/requests/{request_id}/question-draft")
def draft_question(request_id: int, user_id: UserId) -> s.DraftText:
    """Draft a question for the account lead from what is missing or blocking.

    Code lists the missing fields of each line and, for a complete line, what blocks
    staffing. Mistral words the question in English, whatever the language of the
    request. Without a key, on a timeout or on an unusable answer, the deterministic
    sentence is returned.

    Args:
        request_id: Request to check for missing information.
        user_id: Staffing manager preparing the question.

    Returns:
        An unsent question. `ai` is null when the deterministic sentence was used.

    Raises:
        HTTPException: If the request is missing or the caller cannot review it.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        return word_question(conn, requests_data.detail(conn, request_id))


@router.post("/requests/{request_id}/questions")
def ask_question(request_id: int, body: s.TextIn, user_id: UserId) -> s.RequestStatusChange:
    """Record a question and return the request to its account lead.

    Args:
        request_id: Unstaffed request needing clarification.
        body: Question reviewed by the manager.
        user_id: Staffing manager asking the question.

    Returns:
        The request id and its "needs_info" status.

    Raises:
        HTTPException: If the request is inaccessible, staffing has started or
            the question is blank.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        status = flow.lock_request(conn, request_id)
        diff = []
        if status not in {"needs_info", "ready_to_staff", "submitted"}:
            has_confirmed = (
                conn.execute(
                    """SELECT 1 FROM assignments a
                       JOIN request_lines l USING (line_id)
                       WHERE l.request_id=%s AND a.status='confirmed' LIMIT 1""",
                    (request_id,),
                ).fetchone()
                is not None
            )
            if status != "proposed" or has_confirmed:
                raise HTTPException(409, "Only unstaffed requests can be sent for clarification.")
            removed = conn.execute(
                """DELETE FROM assignments
                   WHERE status='proposed'
                     AND line_id IN (SELECT line_id FROM request_lines WHERE request_id=%s)
                   RETURNING line_id""",
                (request_id,),
            ).fetchall()
            diff = planning.restore_on_site(conn, [line_id for (line_id,) in removed])
        if not body.text.strip():
            raise HTTPException(422, "Please enter a question.")
        conn.execute(
            "UPDATE staffing_requests SET status='needs_info' WHERE request_id=%s", (request_id,)
        )
        flow.record(
            conn,
            request_id,
            user_id,
            "question_asked",
            "Asked for more information",
            text=body.text.strip(),
            diff=diff,
        )
        return s.RequestStatusChange(request_id=request_id, status="needs_info")


@router.post("/requests/{request_id}/confirm")
def confirm_request(
    request_id: int, body: s.ConfirmStaffingIn, user_id: UserId
) -> s.RequestStatusChange:
    """Confirm the reviewed assignments together after rechecking availability.

    Args:
        request_id: Request with a team awaiting confirmation.
        body: Event id from the request detail shown to the manager.
        user_id: Staffing manager approving the bookings.

    Returns:
        The request id and its status. Partial coverage is confirmed. A review that
        only releases outdated bookings returns the request to the staffing queue.

    Raises:
        HTTPException: If the request is inaccessible, the review is stale, nothing awaits
            confirmation or any proposed booking conflicts with the current schedule.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        return decisions.confirm(conn, request_id, user_id, body.event_id)


@router.get("/requests/{request_id}/conflict-fix")
def get_conflict_fix(request_id: int, user_id: UserId) -> suggestions.FixPreview:
    """Read the current replacement without running a new search.

    Args:
        request_id: Request under review.
        user_id: Staffing manager reviewing the conflict.

    Returns:
        A checked replacement, a preparation state, or null if no preview is pending.

    Raises:
        HTTPException: If the caller cannot review this request.
    """
    with suggestions.fix_snapshot() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        return suggestions.latest_fix(conn, request_id, user_id)


@router.post("/requests/{request_id}/conflict-fix")
def draft_conflict_fix(request_id: int, user_id: UserId) -> s.ConflictFixDraft:
    """Prepare a replacement for the first conflicting period.

    Args:
        request_id: Request whose proposed assignments contain a conflict.
        user_id: Staffing manager reviewing the replacement.

    Returns:
        A proposal id, the affected bookings and a reason for the replacement.

    Raises:
        HTTPException: If the request is inaccessible, no conflict remains or
            no eligible person covers the entire gap.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        return suggestions.retry_fix(conn, request_id, user_id)


@router.post("/requests/{request_id}/conflicts/replace")
def replace_conflict_window(
    tasks: BackgroundTasks, request_id: int, body: s.ConflictReplaceIn, user_id: UserId
) -> s.RequestStatusChange:
    """Stage a manager-chosen candidate to cover one conflicting date window.

    Args:
        tasks: Refresh previews for any remaining conflicts or open lines.
        request_id: Request under review with a scheduling conflict.
        body: Conflict window, reviewed event version and replacement person.
        user_id: Staffing manager resolving the conflict.

    Returns:
        The request id and proposed status. Bookings change only on confirmation.

    Raises:
        HTTPException: If access is denied, the review is stale or the person
            cannot cover the full conflict window.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        result = decisions.replace_conflict(conn, request_id, user_id, body)
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(
    tasks: BackgroundTasks, proposal_id: int, body: s.ApplyProposalIn, user_id: UserId
) -> s.ProposalOutcome:
    """Apply a reviewed proposal if its request version is still current.

    Args:
        tasks: Refresh suggestions for outstanding needs after approval.
        proposal_id: Pending plan change, staffing options, conflict fix or concession.
        body: Selected option key when choosing between teams, or the confirmation
            of the customer condition attached to a concession.
        user_id: Account authorized to review the proposal.

    Returns:
        The decision and updated request status. Proposed bookings still need
        confirmation. An accepted concession changes the line and reserves nobody.

    Raises:
        HTTPException: If the proposal is inaccessible, stale, already reviewed
            or incompatible with the selected option or current request.
    """
    with db.connect() as conn:
        result = decisions.decide(
            conn, proposal_id, user_id, True, body.option_key, body.condition_confirmed
        )
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/proposals/{proposal_id}/revert")
def revert_proposal(tasks: BackgroundTasks, proposal_id: int, user_id: UserId) -> s.ProposalOutcome:
    """Restore the need changed by an accepted concession while nobody is assigned.

    Args:
        tasks: Refresh the line's suggestions for the restored need.
        proposal_id: Accepted concession.
        user_id: Account lead of the customer.

    Returns:
        The reverted outcome and the unchanged request status.

    Raises:
        HTTPException: If the concession is inaccessible, not in force, under review,
            people are already assigned or a split can no longer be merged.
    """
    with db.connect() as conn:
        result = concessions.revert(conn, proposal_id, user_id)
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal_id: int, user_id: UserId, body: s.RejectProposalIn | None = None
) -> s.ProposalOutcome:
    """Discard a pending proposal and keep the current plan intact.

    Args:
        proposal_id: Preview to discard.
        user_id: Account authorized to review the proposal.
        body: Optional reason, kept for the staffing manager when a concession is declined.

    Returns:
        The rejection and unchanged request status.

    Raises:
        HTTPException: If the proposal is inaccessible, already reviewed or
            belongs to an inactive request.
    """
    with db.connect() as conn:
        reason = body.reason if body else None
        return decisions.decide(conn, proposal_id, user_id, False, reason=reason)
