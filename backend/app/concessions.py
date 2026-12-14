"""Offer one lowered skill level on a line nobody can staff, for the account lead to decide.

The staffing manager sends a concession, the customer's account lead accepts or declines
it, and only then does the line's requirement change. Nobody is reserved at any step:
after an acceptance the manager still proposes and confirms a team as usual.
"""

from fastapi import HTTPException
from psycopg import Connection
from pydantic import BaseModel

from app import access, flow, matching, requests_data
from app.ai.concessions import verified_quotes
from app.api import schemas as s

# A line can only be revisited while no team on the request is waiting for a review.
OPEN = {"ready_to_staff", "confirmed"}
MAX_VARIANTS = 3


class Payload(BaseModel):
    """What both roles reviewed, stored with the proposal and checked again at the decision."""

    line_id: int
    line_label: str
    variant: s.ConcessionVariant
    note: str
    condition: str | None
    evidence: list[s.Evidence]


def _change(variant: s.ConcessionVariant) -> str:
    """Word a concession for the activity feed.

    Args:
        variant: Skill and levels of the concession.

    Returns:
        For example "lowering Cloud infrastructure from Expert to Advanced".
    """
    before, after = s.SKILL_LEVELS[variant.from_level], s.SKILL_LEVELS[variant.to_level]
    return f"lowering {variant.skill_name} from {before} to {after}"


def _level_change(sent: Payload, before: int, after: int) -> s.FieldChange:
    """Describe a level change on one line for the request history.

    Args:
        sent: Concession naming the line and the skill.
        before: Level required until now.
        after: Level required from now on.

    Returns:
        A field change with the level names shown in the application.
    """
    return s.FieldChange(
        line_id=sent.line_id,
        line_label=sent.line_label,
        field=f"{sent.variant.skill_name} level",
        before=s.SKILL_LEVELS[before],
        after=s.SKILL_LEVELS[after],
    )


def _set_level(conn: Connection, sent: Payload, level: int) -> None:
    """Change the minimum level of the conceded skill. It stays mandatory.

    Args:
        conn: Transaction holding the request lock.
        sent: Concession naming the line and the skill.
        level: New minimum level.
    """
    conn.execute(
        "UPDATE line_skills SET min_level=%s WHERE line_id=%s AND skill_id=%s",
        (level, sent.line_id, sent.variant.skill_id),
    )


def _request_id(conn: Connection, line_id: int) -> int:
    """Find the request that owns a line.

    Args:
        conn: Open database connection.
        line_id: Line selected in the staffing workspace.

    Returns:
        The id of its request.

    Raises:
        HTTPException: 404 for an unknown line.
    """
    row = conn.execute(
        "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    return row[0]


def _line(request: s.RequestDetail, line_id: int) -> s.RequestLine:
    """Pick one line of a loaded request.

    Args:
        request: Request that owns the line.
        line_id: Line to return.

    Returns:
        The line with its skills, assignments and latest concession.
    """
    return next(line for line in request.lines if line.line_id == line_id)


def blocker(conn: Connection, request: s.RequestDetail, line: s.RequestLine) -> str | None:
    """Say why no concession applies, keeping conforming teams in the normal flow.

    Args:
        conn: Connection used to search for people under the current requirements.
        request: Request that owns the line.
        line: Line the manager is trying to staff.

    Returns:
        A reason to show, or None when the line is complete, vacant, still at its
        original levels and nobody can contribute as requested.

    Raises:
        HTTPException: 422 if the line has no customer working day.
    """
    if request.status not in OPEN:
        return "A concession needs a request that is ready to staff or confirmed."
    if line.missing_fields:
        return "Complete the request line before offering a concession."
    if line.assignments:
        return "This line already has people assigned."
    if line.concession and line.concession.status == "accepted":
        return "One skill level has already been lowered on this line."
    if matching.options(conn, line.line_id):
        return "People are available under the current requirements."
    return None


def variants(conn: Connection, line: s.RequestLine) -> list[s.ConcessionVariant]:
    """Simulate each mandatory skill one level lower and keep those that unlock coverage.

    Only one skill moves at a time and it stays mandatory. A level of 1 cannot be
    lowered, because an unrecorded skill would then qualify. Each simulation runs the
    usual solver, so leave, holidays and bookings are deducted day by day.

    Args:
        conn: Connection used by the solver.
        line: Complete line nobody can staff as requested.

    Returns:
        At most three variants, widest projected coverage first, with keys A to C.
        Each carries the solver's first plan, the one that maximises daily coverage.
    """
    demand = line.staffing.demand_fte_days
    found = []
    for skill in line.skills:
        if not skill.required or skill.min_level < 2:
            continue
        plans = matching.options(conn, line.line_id, lowered_skill_id=skill.skill_id)
        if not plans:
            continue
        found.append(
            s.ConcessionVariant(
                key="",
                skill_id=skill.skill_id,
                skill_name=skill.name,
                from_level=skill.min_level,
                to_level=skill.min_level - 1,
                covered_fte_days=round(demand - plans[0].short_days, 3),
                demand_fte_days=demand,
                uncovered=plans[0].uncovered,
                assignments=plans[0].assignments,
            )
        )
    found.sort(key=lambda variant: (-variant.covered_fte_days, variant.skill_id))
    kept = found[:MAX_VARIANTS]
    for key, variant in zip("ABC", kept, strict=False):
        variant.key = key
    return kept


def review(conn: Connection, line_id: int) -> tuple[s.RequestDetail, s.ConcessionVariants]:
    """Compute what a manager can offer on a line, without saving or reserving anything.

    Args:
        conn: Connection authorized for the staffing workspace.
        line_id: Line selected by the manager.

    Returns:
        The request and its variants, or the reason none is offered.

    Raises:
        HTTPException: 404 for an unknown line or 422 if it has no customer working day.
    """
    request = requests_data.detail(conn, _request_id(conn, line_id))
    line = _line(request, line_id)
    reason = blocker(conn, request, line)
    found = [] if reason else variants(conn, line)
    if not reason and not found:
        reason = (
            "Lowering one required level does not make anyone available. "
            "Revisit the dates, the region or the skills with the account lead."
        )
    return request, s.ConcessionVariants(
        line_id=line_id, event_id=request.event_id, blocker=reason, variants=found
    )


def send(
    conn: Connection, line_id: int, user_id: int, body: s.SendConcessionIn
) -> s.RequestStatusChange:
    """Record a concession for the account lead after recomputing it under the request lock.

    The event is written first and the proposal is tied to the version it creates.
    Sending therefore never makes the concession stale by itself. Any later event does.

    Args:
        conn: Transaction that will hold the request lock.
        line_id: Line nobody can staff as requested.
        user_id: Staffing manager sending the concession.
        body: Chosen skill, reviewed version, risk note, optional condition and quotes.

    Returns:
        The request id and its unchanged status.

    Raises:
        HTTPException: 404 for an unknown line, 409 if the request changed, the line no
            longer qualifies or the variant disappeared, 422 for an unverifiable quote.
    """
    request_id = _request_id(conn, line_id)
    status = flow.lock_request(conn, request_id)
    request = requests_data.detail(conn, request_id)
    if request.event_id != body.event_id:
        raise HTTPException(409, "Request changed. Refresh and review the concessions again.")
    line = _line(request, line_id)
    reason = blocker(conn, request, line)
    if reason:
        raise HTTPException(409, reason)
    variant = next((v for v in variants(conn, line) if v.skill_id == body.skill_id), None)
    if variant is None:
        raise HTTPException(409, "This concession is no longer available. Refresh the list.")

    team = {assignment.person_id for assignment in variant.assignments}
    bios = dict(
        conn.execute("SELECT person_id, bio FROM people WHERE person_id = ANY(%s)", (sorted(team),))
    )
    try:
        evidence = verified_quotes(body.evidence, team, bios)
    except ValueError:
        raise HTTPException(
            422, "Each quote must be copied from the profile of a person in the projected team."
        ) from None

    sent = Payload(
        line_id=line_id,
        line_label=line.label,
        variant=variant,
        note=body.note,
        condition=body.condition or None,
        evidence=evidence,
    )
    # Only the latest concession on a line can be decided.
    conn.execute(
        """UPDATE proposals SET status='rejected'
           WHERE request_id=%s AND kind='concession' AND status='pending'
             AND payload->>'line_id'=%s""",
        (request_id, str(line_id)),
    )
    text = sent.note
    if sent.condition:
        text += f"\nCustomer condition: {sent.condition}"
    summary = f"Proposed {_change(variant)} on {line.label}"
    flow.record(conn, request_id, user_id, "concession_proposed", summary, text=text)
    flow.save(
        conn,
        request_id,
        user_id,
        "concession",
        sent.model_dump(mode="json"),
        flow.version(conn, request_id),
    )
    return s.RequestStatusChange(request_id=request_id, status=status)


def _obstacle(
    conn: Connection, request: s.RequestDetail, line: s.RequestLine, sent: Payload
) -> str | None:
    """Explain why a sent concession can no longer be applied as it was reviewed.

    Leave and other requests change capacity without changing this request's version,
    so the projected team is recomputed and compared with the one both roles saw.

    Args:
        conn: Connection used to recompute the variants.
        request: Current request.
        line: Line targeted by the concession.
        sent: Concession stored when the manager sent it.

    Returns:
        A reason to show, or None if the same people still cover the same days.
    """
    reason = blocker(conn, request, line)
    if reason:
        return reason
    for variant in variants(conn, line):
        if (
            variant.skill_id == sent.variant.skill_id
            and variant.assignments == sent.variant.assignments
        ):
            return None
    return (
        "Availability changed since this concession was sent. "
        "Ask the staffing manager for an updated one."
    )


def accept(
    conn: Connection, request_id: int, user_id: int, payload: dict, condition_confirmed: bool
) -> None:
    """Lower the level on the line once the account lead agrees. Reserve nobody.

    Args:
        conn: Transaction holding the request lock, after the version check.
        request_id: Request that owns the line.
        user_id: Account lead of the customer.
        payload: Concession stored when the manager sent it.
        condition_confirmed: Explicit confirmation of the customer condition, if any.

    Raises:
        HTTPException: 422 if a condition is not confirmed, 409 if the line no longer
            qualifies or the projected team changed.
    """
    sent = Payload.model_validate(payload)
    if sent.condition and not condition_confirmed:
        raise HTTPException(422, "Confirm the customer condition before applying this level.")
    request = requests_data.detail(conn, request_id)
    reason = _obstacle(conn, request, _line(request, sent.line_id), sent)
    if reason:
        raise HTTPException(409, reason)
    _set_level(conn, sent, sent.variant.to_level)
    flow.record(
        conn,
        request_id,
        user_id,
        "concession_accepted",
        f"Accepted {_change(sent.variant)} on {sent.line_label}",
        text=f"Customer condition confirmed: {sent.condition}" if sent.condition else None,
        diff=[_level_change(sent, sent.variant.from_level, sent.variant.to_level)],
    )


def decline(conn: Connection, request_id: int, user_id: int, payload: dict) -> None:
    """Record the refusal so the staffing manager sees it. The need stays as it was.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request that owns the line.
        user_id: Account lead of the customer.
        payload: Concession stored when the manager sent it.
    """
    sent = Payload.model_validate(payload)
    summary = f"Declined {_change(sent.variant)} on {sent.line_label}"
    flow.record(conn, request_id, user_id, "concession_declined", summary)


def revert(conn: Connection, proposal_id: int, user_id: int) -> s.ProposalOutcome:
    """Restore the original level of an accepted concession while the line is vacant.

    Args:
        conn: Transaction that locks the request before the proposal.
        proposal_id: Accepted concession.
        user_id: Account lead of the customer.

    Returns:
        The reverted outcome and the unchanged request status.

    Raises:
        HTTPException: 404 for an unknown concession or another lead's request, 403 for
            another role, 409 if it is not in force, a review is pending or people are
            already assigned at the lower level.
    """
    row = conn.execute(
        "SELECT request_id FROM proposals WHERE proposal_id=%s AND kind='concession'",
        (proposal_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Proposal not found.")
    request_id = row[0]
    access.request_role(conn, user_id, request_id, "account_lead")
    status = flow.lock_request(conn, request_id)
    row = conn.execute(
        "SELECT payload FROM proposals WHERE proposal_id=%s AND status='applied' FOR UPDATE",
        (proposal_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "This concession is not in force. Refresh this request.")
    if status not in OPEN:
        raise HTTPException(409, "Finish the current review before restoring the level.")
    sent = Payload.model_validate(row[0])
    assigned = conn.execute(
        "SELECT 1 FROM assignments WHERE line_id=%s AND status IN ('confirmed','proposed') LIMIT 1",
        (sent.line_id,),
    ).fetchone()
    if assigned:
        raise HTTPException(
            409, "People are already assigned at the lower level. Ask the staffing manager first."
        )
    _set_level(conn, sent, sent.variant.from_level)
    conn.execute("UPDATE proposals SET status='reverted' WHERE proposal_id=%s", (proposal_id,))
    before = s.SKILL_LEVELS[sent.variant.from_level]
    flow.record(
        conn,
        request_id,
        user_id,
        "concession_reverted",
        f"Restored {sent.variant.skill_name} to {before} on {sent.line_label}",
        diff=[_level_change(sent, sent.variant.to_level, sent.variant.from_level)],
    )
    return s.ProposalOutcome(
        proposal_id=proposal_id, outcome="reverted", request_id=request_id, status=status
    )


def check_availability(conn: Connection, request: s.RequestDetail) -> None:
    """Tell both roles whether the people behind a concession are still available.

    Runs when one request is opened. A pending concession is available when the
    projected team is unchanged. An accepted one is available while a team exists at
    the lower level. Lines with people assigned keep `team_available` at null.

    Args:
        conn: Connection reading current capacity.
        request: Request about to be returned, updated in place.
    """
    if request.status == "cancelled":
        return
    for line in request.lines:
        concession = line.concession
        if not concession or line.assignments or line.missing_fields:
            continue
        try:
            if concession.status == "pending":
                payload = conn.execute(
                    "SELECT payload FROM proposals WHERE proposal_id=%s", (concession.proposal_id,)
                ).fetchone()[0]
                sent = Payload.model_validate(payload)
                concession.team_available = _obstacle(conn, request, line, sent) is None
            elif concession.status == "accepted":
                concession.team_available = bool(matching.options(conn, line.line_id))
        except HTTPException:
            # A later plan change can leave the line without any customer working day.
            concession.team_available = False
