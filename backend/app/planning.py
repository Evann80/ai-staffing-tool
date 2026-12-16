"""Simulate changes on a line and replace only the bookings under review."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from fastapi import HTTPException
from psycopg import Connection

from app import flow, matching
from app.ai.fixes import FixAdvice
from app.api import schemas as s
from app.request_actions import validate_line
from app.request_coverage import booked_days, outdated_lines
from app.requests_data import detail

EDITABLE = {"start_date", "end_date", "fte", "headcount", "region_code", "remote_ok"}
# Said by code whenever the person covering a gap already works next to it on the line.
AVOIDS_HANDOVER = "Keeping the same person on adjacent dates avoids an extra handover."


def manual_diff(request: s.RequestDetail, body: s.ManualPlanChange) -> list[s.FieldChange]:
    """Compare a manual edit with the current values of one request line.

    Args:
        request: Current request with its lines.
        body: Target line and replacement values entered by the account lead.

    Returns:
        Before and after values for fields that changed. Omitted fields stay intact.

    Raises:
        HTTPException: 422 if the line does not belong to this request.
    """
    line = next((line for line in request.lines if line.line_id == body.line_id), None)
    if not line:
        raise HTTPException(422, "Choose a line on this request.")
    return [
        s.FieldChange(
            line_id=line.line_id,
            line_label=line.label,
            field=key,
            before=str(getattr(line, key)) if getattr(line, key) is not None else None,
            after=str(value),
        )
        for key, value in body.model_dump(exclude_none=True, exclude={"line_id"}).items()
        if value != getattr(line, key)
    ]


def revised_lines(
    conn: Connection, request: s.RequestDetail, changes: list[s.FieldChange]
) -> list[tuple[s.RequestLine, s.LineIn]]:
    """Validate all edits against the current request before writing any line.

    Args:
        conn: Connection used to check calendar dates, regions and skills.
        request: Current request supplying the unchanged fields.
        changes: Proposed field values grouped by line during validation.

    Returns:
        Each affected line paired with its validated replacement in request order.

    Raises:
        HTTPException: 422 for empty edits, unknown lines or invalid staffing values.
        ValidationError: If the merged fields do not satisfy the line schema.
    """
    edits = defaultdict(dict)
    for change in changes:
        if change.field not in EDITABLE or change.after is None:
            raise HTTPException(422, "This change needs manual review.")
        edits[change.line_id][change.field] = change.after
    pairs = []
    for line in request.lines:
        if line.line_id not in edits:
            continue
        revised = s.LineIn.model_validate({**line.model_dump(), **edits.pop(line.line_id)})
        validate_line(conn, revised)
        pairs.append((line, revised))
    if edits or not pairs:
        raise HTTPException(422, "Choose a line and specify what should change.")
    return pairs


def stage(conn: Connection, line_id: int, team: list[s.ProposedAssignment]) -> None:
    """Replace one line's proposed bookings while keeping confirmed bookings in force.

    Args:
        conn: Transaction that replaces the draft.
        line_id: Line under review.
        team: Complete proposed schedule for this line, including any handovers.

    Raises:
        HTTPException: 409 if the proposed team is empty.
    """
    if not team:
        raise HTTPException(409, "Choose a staffing option with available people.")
    conn.execute(
        "UPDATE assignments SET status='released' WHERE line_id=%s AND status='proposed'",
        (line_id,),
    )
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO assignments(line_id,person_id,start_date,end_date,fte,status)
               VALUES (%s,%s,%s,%s,%s,'proposed')""",
            [(line_id, a.person_id, a.start_date, a.end_date, a.fte) for a in team],
        )


def restore_on_site(conn: Connection, line_ids: list[int]) -> list[s.FieldChange]:
    """Undo the remote work that a removed draft had allowed.

    Choosing a team from another region allows remote work on the line at once. That
    choice is only final once the team is confirmed. Remote work allowed by the account
    lead, or by a confirmed team, is kept.

    Args:
        conn: Transaction holding the request lock, after the draft was removed.
        line_ids: Lines that no longer have a proposed team.

    Returns:
        One change per line that is on site again, for the request history.
    """
    rows = conn.execute(
        """
        UPDATE request_lines l SET remote_ok = false
        WHERE l.line_id = ANY(%s) AND l.remote_ok AND (
            -- Was the last change to this setting made by a draft nobody confirmed?
            SELECT e.type = 'proposed' AND NOT EXISTS (
                       SELECT 1 FROM request_events later
                       WHERE later.request_id = e.request_id
                         AND later.type = 'confirmed' AND later.event_id > e.event_id)
            FROM request_events e
            CROSS JOIN jsonb_to_recordset(e.diff) AS change(line_id integer, field text)
            WHERE e.request_id = l.request_id
              AND change.line_id = l.line_id AND change.field = 'remote_ok'
            ORDER BY e.event_id DESC LIMIT 1)
        RETURNING l.line_id, l.label
        """,
        (line_ids,),
    ).fetchall()
    return [
        s.FieldChange(
            line_id=line_id, line_label=label, field="remote_ok", before="true", after="false"
        )
        for line_id, label in rows
    ]


def shifted_team(line: s.RequestLine, new: s.LineIn) -> list[s.ProposedAssignment]:
    """Move confirmed bookings by the change in the line's start date.

    Args:
        line: Original dates, allocation per seat and existing bookings.
        new: Revised dates and allocation per seat.

    Returns:
        Proposed bookings clipped to the new period. Bookings that reached the
        old end follow the new end. Partial allocations stay capped at their old FTE.
    """
    team = []
    if not line.assignments:
        return team
    offset = new.start_date - line.start_date
    for a in line.assignments:
        if a.status != "confirmed":
            continue
        start = a.start_date + offset
        end = (
            new.end_date if a.end_date == line.end_date else min(a.end_date + offset, new.end_date)
        )
        if start <= end:
            team.append(
                s.ProposedAssignment(
                    person_id=a.person.person_id,
                    full_name=a.person.full_name,
                    start_date=start,
                    end_date=end,
                    fte=new.fte if a.fte == line.fte else min(new.fte, a.fte),
                )
            )
    return team


def change_plan(conn: Connection, request_id: int, user_id: int, payload: dict) -> str:
    """Update approved demand and stage revised bookings for manager review.

    Fewer seats, a different region or a switch to on-site work trigger a new
    search on staffed lines. Other edits shift the existing team.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request whose version was checked at approval.
        user_id: Account lead approving the change.
        payload: Saved field changes and the text to record in the activity feed.

    Returns:
        "proposed" if bookings were staged for review or existing bookings no
        longer fit their line. Changes to unstaffed lines alone keep the current
        "ready_to_staff" or "confirmed" status.

    Raises:
        HTTPException: If a review is pending, the edits fail validation or a new
            search finds no team under the new constraints.
    """
    request = detail(conn, request_id)
    if request.status in {"proposed", "needs_info"}:
        raise HTTPException(409, "Finish the current review before changing the plan.")
    status = request.status
    diff = [s.FieldChange.model_validate(d) for d in payload["diff"]]
    for line, new in revised_lines(conn, request, diff):
        conn.execute(
            """UPDATE request_lines SET start_date=%s,end_date=%s,headcount=%s,fte=%s,
               region_code=%s,remote_ok=%s WHERE line_id=%s""",
            (
                new.start_date,
                new.end_date,
                new.headcount,
                new.fte,
                new.region_code,
                new.remote_ok,
                line.line_id,
            ),
        )
        if line.assignments:
            team = shifted_team(line, new)
            if (
                new.headcount < line.headcount
                or new.region_code != line.region_code
                or (line.remote_ok and not new.remote_ok)
            ):
                replacements = matching.options(conn, line.line_id)
                if not replacements:
                    raise HTTPException(409, "No eligible team for the new constraints.")
                team = replacements[0].assignments
            # Nobody may be left once bookings are clipped to the new dates.
            if team:
                stage(conn, line.line_id, team)
                status = "proposed"
    # Bookings that no longer fit a revised line wait for the manager, even without a draft.
    if outdated_lines(conn, [request_id]):
        status = "proposed"
    conn.execute("UPDATE staffing_requests SET status=%s WHERE request_id=%s", (status, request_id))
    flow.record(
        conn,
        request_id,
        user_id,
        "plan_changed",
        "Updated the staffing plan",
        text=payload["text"],
        diff=diff,
    )
    return status


def _working_days(conn: Connection, request_id: int, line_id: int) -> list[date]:
    """List the days a line needs people, without weekends and customer holidays.

    Args:
        conn: Connection used to read the calendar.
        request_id: Request holding the line.
        line_id: Line whose current dates apply.

    Returns:
        Ordered working days of the line.
    """
    return [day for day, _ in booked_days(conn, [request_id])[line_id]]


def _build_replacement_team(
    line: s.RequestLine,
    old: s.LineAssignment,
    start: date,
    end: date,
    replacement: s.PersonRef,
    working_days: list[date],
) -> list[s.ProposedAssignment]:
    """Build the revised proposed assignments after carving out one conflicting period.

    Args:
        line: Line holding the current proposed schedule.
        old: Conflicting proposed assignment to shorten or split.
        start: First day of the conflict window.
        end: Last day of the conflict window.
        replacement: Person covering the conflicting days.
        working_days: Days the line needs people.

    Returns:
        Proposed assignments with the conflicting dates reassigned to the replacement.
        What is left before or after them is dropped if it holds no working day.
    """
    team = []
    for a in line.assignments:
        if a.status != "proposed":
            continue
        spans = [(a.person, a.start_date, a.end_date)]
        if a.assignment_id == old.assignment_id:
            spans = [
                (old.person, old.start_date, start - timedelta(days=1)),
                (replacement, start, end),
                (old.person, end + timedelta(days=1), old.end_date),
            ]
        for person, first, last in spans:
            if any(first <= day <= last for day in working_days):
                team.append(
                    s.ProposedAssignment(
                        **person.model_dump(), start_date=first, end_date=last, fte=a.fte
                    )
                )
    return team


def replace_conflict(
    conn: Connection,
    request: s.RequestDetail,
    assignment_id: int,
    start: date,
    end: date,
    person_id: int,
    include_remote: bool = False,
) -> tuple[int, list[s.ProposedAssignment], s.PersonRef, s.PersonRef, bool]:
    """Validate and build a manual replacement for a specific conflicting window.

    Args:
        conn: Connection holding the request lock.
        request: Current request detail with active conflicts and proposed bookings.
        assignment_id: Conflicting proposed assignment to adjust.
        start: First day of the conflict window.
        end: Last day of the conflict window.
        person_id: Candidate chosen manually by the staffing manager.
        include_remote: Allow a replacement from another region and enable remote on the line.

    Returns:
        The line id, revised proposed assignments, replaced person, replacement person,
        and whether remote work must be enabled on the line.

    Raises:
        HTTPException: 409 if the conflict changed, the person is already on the line during
            that window, or the person cannot cover the full gap.
    """
    gap = next(
        (
            c
            for c in request.conflicts
            if c.assignment_id == assignment_id and c.start_date == start and c.end_date == end
        ),
        None,
    )
    if not gap:
        raise HTTPException(409, "This conflict changed. Refresh and review the schedule.")
    line, old = next(
        (line, a)
        for line in request.lines
        for a in line.assignments
        if a.assignment_id == gap.assignment_id
    )
    busy = {
        a.person.person_id
        for a in line.assignments
        if a.status == "proposed" and a.start_date <= end and a.end_date >= start
    }
    if person_id in busy:
        raise HTTPException(409, "This person is already assigned on this need during these dates.")
    available = matching.replacements(conn, line.line_id, start, end, old.fte, include_remote)
    pick = next((c for c in available if c.person.person_id == person_id), None)
    if not pick:
        raise HTTPException(
            409, "This person cannot cover every working day of the conflict with required skills."
        )
    replacement = s.PersonRef.model_validate(pick.person.model_dump())
    enable_remote = (
        include_remote
        and not line.remote_ok
        and line.region_code is not None
        and pick.person.region_code != line.region_code
    )
    days = _working_days(conn, request.request_id, line.line_id)
    team = _build_replacement_team(line, old, start, end, replacement, days)
    return line.line_id, team, old.person, replacement, enable_remote


@dataclass(frozen=True)
class FixShortlist:
    """The first conflict of a request and everyone who can cover it entirely.

    Attributes:
        gap: Conflict to cover.
        line: Line whose proposed schedule has the conflict.
        old: Conflicting proposed assignment.
        ranked: Eligible people, best first. Someone on an adjacent booking comes
            before a higher score.
        adjacent: People already on the line within three days of the gap.
        working_days: Days the line needs people.
    """

    gap: s.Conflict
    line: s.RequestLine
    old: s.LineAssignment
    ranked: list[s.Candidate]
    adjacent: set[int]
    working_days: list[date]


def fix_shortlist(conn: Connection, request: s.RequestDetail) -> FixShortlist:
    """Find who can replace the conflicting person over the first conflicting period.

    Args:
        conn: Connection used to check qualifications and daily availability.
        request: Current request with its conflicts and proposed assignments.

    Returns:
        The conflict and the eligible people, ranked.

    Raises:
        HTTPException: 409 if there is no conflict or no one can cover the whole gap.
    """
    if not request.conflicts:
        raise HTTPException(409, "No conflicts remain.")
    gap = request.conflicts[0]
    line, old = next(
        (line, a)
        for line in request.lines
        for a in line.assignments
        if a.assignment_id == gap.assignment_id
    )
    start, end = gap.start_date, gap.end_date
    available = matching.replacements(conn, line.line_id, start, end, old.fte)
    # Candidates ignore the line being replaced. Explicitly protect the other seats.
    busy = {
        a.person.person_id
        for a in line.assignments
        if a.status == "proposed" and a.start_date <= end and a.end_date >= start
    }
    adjacent = {
        a.person.person_id
        for a in line.assignments
        if a.status == "proposed"
        and (0 < (a.start_date - end).days <= 3 or 0 < (start - a.end_date).days <= 3)
    }
    eligible = [c for c in available if c.person.person_id not in busy]
    if not eligible:
        raise HTTPException(
            409, "No single replacement covers this gap. Compare full-line options."
        )
    # A stable sort keeps the first of several equal candidates in front, like max().
    ranked = sorted(
        eligible, key=lambda c: (c.person.person_id in adjacent, c.score), reverse=True
    )
    days = _working_days(conn, request.request_id, line.line_id)
    return FixShortlist(gap, line, old, ranked, adjacent, days)


def _fix_payload(shortlist: FixShortlist, pick: s.Candidate, rationale: str) -> dict:
    """Describe the fix that puts one eligible person on the conflicting period.

    Args:
        shortlist: Conflict and line the fix applies to.
        pick: Eligible person chosen to cover the gap.
        rationale: Reason shown to the manager.

    Returns:
        The revised team for the affected line, the two changes and the rationale.
    """
    gap, line, old = shortlist.gap, shortlist.line, shortlist.old
    start, end = gap.start_date, gap.end_date
    replacement = s.PersonRef.model_validate(pick.person.model_dump())
    changes = [
        s.ConflictFixChange(
            action=action, assignment_id=aid, person=p, start_date=start, end_date=end, fte=old.fte
        )
        for action, aid, p in [("end", old.assignment_id, old.person), ("add", None, replacement)]
    ]
    team = _build_replacement_team(line, old, start, end, replacement, shortlist.working_days)
    return {
        "line_id": line.line_id,
        "conflict": gap.model_dump(mode="json"),
        "assignments": [a.model_dump(mode="json") for a in team],
        "changes": [c.model_dump(mode="json") for c in changes],
        "rationale": rationale,
    }


def propose_fix(conn: Connection, request: s.RequestDetail) -> dict:
    """Replace only the first conflicting period in the proposed schedule.

    Args:
        conn: Connection used to check qualifications and daily availability.
        request: Current request with its conflicts and proposed assignments.

    Returns:
        The revised team for the affected line, the two changes and a rationale.
        A person on an adjacent booking takes precedence over a higher score.

    Raises:
        HTTPException: 409 if there is no conflict or no one can cover the whole gap.
    """
    shortlist = fix_shortlist(conn, request)
    pick = shortlist.ranked[0]
    reason = (
        AVOIDS_HANDOVER
        if pick.person.person_id in shortlist.adjacent
        else "The other assignments stay in place."
    )
    rationale = (
        f"{pick.person.full_name} meets the skill requirements and has "
        f"{shortlist.old.fte:g} FTE available on every affected working day. {reason}"
    )
    return _fix_payload(shortlist, pick, rationale)


def advised_fix(conn: Connection, request: s.RequestDetail, advice: FixAdvice) -> dict | None:
    """Build the fix around the person Mistral chose, after rechecking that choice.

    The model was asked before the request was locked. Eligibility is computed again
    here, so a pick that no longer covers the gap is simply dropped.

    Args:
        conn: Connection used to check qualifications and daily availability.
        request: Current request with its conflicts and proposed assignments.
        advice: Verified pick for a conflict of this request.

    Returns:
        The fix with the model's rationale, its checked excerpts and its attribution,
        or None when the conflict changed or the person is no longer eligible. Code
        adds that an adjacent person avoids a handover.

    Raises:
        HTTPException: 409 if there is no conflict or no one can cover the whole gap.
    """
    shortlist = fix_shortlist(conn, request)
    if shortlist.gap.model_dump(mode="json") != advice.conflict:
        return None
    pick = next((c for c in shortlist.ranked if c.person.person_id == advice.person_id), None)
    if pick is None:
        return None
    # Whether the pick avoids a handover is a fact about dates: code states it.
    adjacent = advice.person_id in shortlist.adjacent
    rationale = f"{advice.rationale} {AVOIDS_HANDOVER}" if adjacent else advice.rationale
    payload = _fix_payload(shortlist, pick, rationale)
    payload["ai"] = advice.ai.model_dump()
    payload["evidence"] = [quote.model_dump() for quote in advice.evidence]
    return payload
