"""Read staffing requests and derive the queue and detail views from the same data."""

from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app import flow
from app.api.schemas import (
    Actor,
    Event,
    LastEvent,
    LineAssignment,
    LineConcession,
    LineIn,
    LineSummary,
    PendingQuestion,
    PersonRef,
    Queue,
    QueueCounts,
    RequestDetail,
    RequestLine,
    RequestList,
    RequestSummary,
    SharedExcerpt,
    StatusStep,
)
from app.request_coverage import (
    Workdays,
    booked_days,
    confirmation_coverage,
    line_coverage,
    outdated_lines,
    request_coverage,
)
from app.request_dates import contract_warning


def missing_fields(line: LineIn) -> list[str]:
    """List what the account lead still needs to supply.

    Args:
        line: A draft or persisted line.

    Returns:
        Display labels in form order.
    """
    fields = [
        (line.headcount, "Headcount"),
        (line.fte, "Allocation"),
        (line.start_date, "Start date"),
        (line.end_date, "End date"),
        (line.region_code, "Region"),
    ]
    missing = [label for value, label in fields if value is None]
    if not line.skills:
        missing.append("Skills")
    return missing


def assignments_by_line(
    conn: Connection, request_ids: list[int]
) -> dict[int, list[LineAssignment]]:
    """Read both confirmed and proposed assignments for display.

    Args:
        conn: Open database connection.
        request_ids: Requests visible to the caller.

    Returns:
        Current assignments by line, in start date order.
    """
    result = defaultdict(list)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT a.line_id, a.assignment_id, a.start_date, a.end_date, a.fte, a.status,
                   p.person_id, p.full_name, p.city
            FROM assignments a
            JOIN request_lines l USING (line_id)
            JOIN people p USING (person_id)
            WHERE l.request_id = ANY(%s) AND a.status <> 'released'
            ORDER BY a.start_date, a.assignment_id
            """,
            (request_ids,),
        )
        for row in cur:
            assignment = LineAssignment(**row, person=PersonRef(**row))
            result[row["line_id"]].append(assignment)
    return result


def _lines(
    conn: Connection, request_ids: list[int]
) -> tuple[dict[int, list[RequestLine]], dict[int, Workdays]]:
    """Load lines, references and coverage in batches for the selected requests.

    Args:
        conn: Open database connection.
        request_ids: Requests visible to the caller.

    Returns:
        Lines by request in submission order, and working days by line.
    """
    assignments = assignments_by_line(conn, request_ids)
    days = booked_days(conn, request_ids)
    outdated = outdated_lines(conn, request_ids)
    result = defaultdict(list)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT l.*,
                   coalesce(jsonb_agg(jsonb_build_object(
                       'skill_id', s.skill_id, 'name', s.name,
                       'required', ls.required, 'min_level', ls.min_level
                   ) ORDER BY ls.required DESC, s.name)
                   FILTER (WHERE s.skill_id IS NOT NULL), '[]') AS skills
            FROM request_lines l
            LEFT JOIN line_skills ls USING (line_id)
            LEFT JOIN skills s USING (skill_id)
            WHERE l.request_id = ANY(%s)
            GROUP BY l.line_id
            ORDER BY l.line_id
            """,
            (request_ids,),
        )
        for row in cur:
            line_id = row["line_id"]
            line = LineIn(**row)
            working_days = days.get(line_id, [])
            staffing, uncovered = line_coverage(line, working_days)
            result[row["request_id"]].append(
                RequestLine(
                    **row,
                    missing_fields=missing_fields(line),
                    working_days=len(working_days) if line.start_date and line.end_date else None,
                    staffing=staffing,
                    assignments=assignments[line_id],
                    uncovered=uncovered,
                    outdated_bookings=line_id in outdated,
                )
            )
    return result, days


def _activity(
    conn: Connection, request_ids: list[int]
) -> tuple[dict[int, list[Event]], dict[int, list[StatusStep]]]:
    """Build the activity feed and collapse consecutive identical status snapshots.

    Args:
        conn: Open database connection.
        request_ids: Requests visible to the caller.

    Returns:
        Chronological events and status changes by request.
    """
    events = defaultdict(list)
    histories = defaultdict(list)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT e.request_id, e.event_id, e.type, e.summary, e.text, e.status,
                   coalesce(e.diff, '[]'::jsonb) AS diff, e.created_at AS at, u.full_name, u.role
            FROM request_events e
            LEFT JOIN users u USING (user_id)
            WHERE e.request_id = ANY(%s)
            ORDER BY e.created_at, e.event_id
            """,
            (request_ids,),
        )
        for row in cur:
            request_id = row["request_id"]
            actor = Actor(**row) if row["full_name"] else None
            events[request_id].append(Event(**row, actor=actor))
            steps = histories[request_id]
            if not steps or steps[-1].status != row["status"]:
                steps.append(StatusStep(status=row["status"], at=row["at"]))
    return events, histories


def _concessions(conn: Connection, request_ids: list[int]) -> dict[int, tuple]:
    """Read the latest concession sent on each line, whatever its outcome.

    Args:
        conn: Open database connection.
        request_ids: Requests visible to the caller.

    Returns:
        Proposal id, stored status, version at sending, payload and sender name by line.
    """
    rows = conn.execute(
        """
        SELECT DISTINCT ON (p.payload->>'line_id')
               (p.payload->>'line_id')::int, p.proposal_id, p.status, p.event_id, p.payload,
               u.full_name
        FROM proposals p
        JOIN users u USING (user_id)
        WHERE p.request_id = ANY(%s) AND p.kind = 'concession'
        ORDER BY p.payload->>'line_id', p.proposal_id DESC
        """,
        (request_ids,),
    )
    return {line_id: saved for line_id, *saved in rows}


def _concession(
    saved: tuple, version: int | None, lines: list[RequestLine], open_request: bool
) -> LineConcession:
    """Derive what both roles see from the stored proposal and the current request.

    Args:
        saved: Proposal id, stored status, version at sending, payload and sender name.
        version: Latest event of the request.
        lines: Lines the concession changed: the targeted one, then the role a split added.
        open_request: No draft is under review, so the need can be restored.

    Returns:
        The concession without the projected team, which stays with staffing managers.
        A pending concession is expired once the request has moved on.
    """
    proposal_id, stored, event_id, payload, sender = saved
    status = {"applied": "accepted", "rejected": "declined", "reverted": "reverted"}.get(
        stored, "pending" if event_id == version else "expired"
    )
    variant = payload["variant"]
    # The projected people are listed in the order of the roles they would hold.
    people = [assignment["person_id"] for assignment in variant["assignments"]]
    split = variant["kind"] == "split"
    return LineConcession(
        **variant,
        proposal_id=proposal_id,
        line_id=payload["line_id"],
        status=status,
        note=payload["note"],
        condition=payload["condition"],
        evidence=[
            SharedExcerpt(
                quote=item["quote"], role=people.index(item["person_id"]) + 1 if split else None
            )
            for item in payload["evidence"]
        ],
        reason=payload.get("reason"),
        sent_by=sender,
        can_revert=status == "accepted"
        and open_request
        and not any(line.assignments for line in lines),
    )


def _pending_question(events: list[Event]) -> PendingQuestion | None:
    """Find the most recent unanswered question.

    Args:
        events: Activity of a request awaiting information, oldest first.

    Returns:
        The question, if a manager has asked one since the last answer.
    """
    for event in reversed(events):
        if event.type == "question_answered":
            break
        if event.type == "question_asked" and event.text:
            return PendingQuestion(
                text=event.text,
                asked_by=event.actor.full_name if event.actor else "Orchestral",
                asked_at=event.at,
            )
    return None


def _requests(
    conn: Connection, *, owner_id: int | None = None, request_id: int | None = None
) -> list[RequestDetail]:
    """Read the selected requests, newest first.

    Args:
        conn: Open database connection.
        owner_id: Restrict the list to customers of this account lead.
        request_id: Restrict the result to one authorized request.

    Returns:
        Requests with their lines and activity.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT r.request_id, r.title, r.status, r.created_at, r.engagement_type, r.raw_text,
                   t.start_date AS contract_start, t.end_date AS contract_end,
                   jsonb_build_object('customer_id', c.customer_id, 'name', c.name) AS customer,
                   CASE WHEN t.contract_id IS NOT NULL THEN jsonb_build_object(
                       'contract_id', t.contract_id, 'name', t.name, 'value_eur', t.value_eur,
                       'start_date', t.start_date, 'end_date', t.end_date
                   ) END AS contract,
                   jsonb_build_object('user_id', lead.user_id, 'full_name', lead.full_name,
                                      'role', lead.role) AS account_lead,
                   jsonb_build_object('user_id', u.user_id, 'full_name', u.full_name,
                                      'role', u.role) AS requested_by
            FROM staffing_requests r
            JOIN customers c USING (customer_id)
            LEFT JOIN contracts t ON t.contract_id = r.contract_id
            JOIN users u ON u.user_id = r.requested_by
            JOIN users lead ON lead.user_id = c.account_lead_id
            WHERE (%s::int IS NULL OR c.account_lead_id = %s)
              AND (%s::int IS NULL OR r.request_id = %s)
            ORDER BY r.created_at DESC, r.request_id DESC
            """,
            (owner_id, owner_id, request_id, request_id),
        )
        headers = cur.fetchall()
    if not headers:
        return []

    ids = [row["request_id"] for row in headers]
    lines, days = _lines(conn, ids)
    events, histories = _activity(conn, ids)
    concessions = _concessions(conn, ids)
    requests = []
    for row in headers:
        rid = row["request_id"]
        status = row["status"]
        start, end = row.pop("contract_start"), row.pop("contract_end")
        warnings = []
        if request_id is not None and row["contract"] and start and end:
            for line in lines[rid]:
                if note := contract_warning((start, end), line.start_date, line.end_date):
                    warnings.append(f"{line.label} — {note}")
        conflicts = flow.conflicts(conn, rid) if status == "proposed" else []
        version = max((event.event_id for event in events[rid]), default=None)
        for line in lines[rid]:
            if line.line_id in concessions:
                saved = concessions[line.line_id]
                added = saved[3].get("created_line_id")
                changed = [line, *(other for other in lines[rid] if other.line_id == added)]
                shown = _concession(
                    saved, version, changed, status in {"ready_to_staff", "confirmed"}
                )
                line.concession = shown
                # Both half-time roles of an accepted split carry the same decision.
                if shown.status == "accepted":
                    for other in changed[1:]:
                        other.concession = shown
        requests.append(
            RequestDetail(
                **row,
                event_id=version,
                lines=lines[rid],
                contract_warnings=warnings,
                staffing=request_coverage([line.staffing for line in lines[rid]]),
                events=events[rid],
                status_history=histories[rid],
                pending_question=_pending_question(events[rid]) if status == "needs_info" else None,
                conflicts=conflicts,
                confirmation_coverage=(
                    confirmation_coverage(lines[rid], days)
                    if request_id is not None and status == "proposed" and not conflicts
                    else None
                ),
            )
        )
    return requests


def detail(conn: Connection, request_id: int) -> RequestDetail:
    """Load a single request after the caller has checked access.

    Args:
        conn: Open database connection.
        request_id: Authorized request to read.

    Returns:
        Complete request page.

    Raises:
        HTTPException: 404 if the request does not exist.
    """
    requests = _requests(conn, request_id=request_id)
    if not requests:
        raise HTTPException(404, "Request not found.")
    return requests[0]


def _summary(request: RequestDetail) -> RequestSummary:
    """Reduce a request to the row shared by both lists.

    Args:
        request: Request and its current staffing.

    Returns:
        Summary including the first day with uncovered demand.
    """
    lines = request.lines
    latest = request.events[-1] if request.events else None
    last_event = None
    if latest:
        last_event = LastEvent(
            type=latest.type,
            actor_name=latest.actor.full_name if latest.actor else "Orchestral",
            summary=latest.summary,
            at=latest.at,
        )
    gaps = (gap.start_date for line in lines for gap in line.uncovered)
    return RequestSummary(
        request_id=request.request_id,
        title=request.title,
        customer=request.customer,
        account_lead=request.account_lead,
        engagement_type=request.engagement_type,
        status=request.status,
        staffing=request.staffing,
        created_at=request.created_at,
        start_date=min((line.start_date for line in lines if line.start_date), default=None),
        regions=sorted({line.region_code for line in lines if line.region_code}),
        line_count=len(lines),
        headcount_total=request.staffing.seats_total,
        line_summaries=[LineSummary.model_validate(line, from_attributes=True) for line in lines],
        missing_fields=list(
            dict.fromkeys(field for line in lines for field in line.missing_fields)
        ),
        conflict_count=len({conflict.assignment_id for conflict in request.conflicts}),
        open_seat_from=min(gaps, default=None) if request.status != "cancelled" else None,
        last_event=last_event,
        pending_question=request.pending_question,
        concession_pending=any(
            line.concession and line.concession.status == "pending" for line in lines
        ),
    )


def list_requests(conn: Connection, owner_id: int | None, queue: Queue) -> RequestList:
    """Calculate all counters over the same visible requests before filtering.

    Args:
        conn: Open database connection.
        owner_id: Account lead id, or None for a staffing manager.
        queue: Selected tab.

    Returns:
        Scoped counts and rows ordered by creation for leads and start for managers.
    """
    rows = [_summary(request) for request in _requests(conn, owner_id=owner_id)]
    if owner_id is None:
        rows.sort(key=lambda row: row.start_date or date.max)

    queues = defaultdict(list)
    for row in rows:
        queues[row.status].append(row)
        if row.status not in ("confirmed", "cancelled"):
            queues["open"].append(row)
        if row.status == "confirmed" and row.staffing.state != "fully_staffed":
            queues["open_seats"].append(row)

    queues["all"] = rows
    queues["to_staff"] = queues["ready_to_staff"]
    queues["to_approve"] = queues["proposed"]
    counts = QueueCounts(
        all=len(rows),
        open=len(queues["open"]),
        needs_info=len(queues["needs_info"]),
        to_staff=len(queues["to_staff"]),
        to_approve=len(queues["to_approve"]),
        open_seats=len(queues["open_seats"]),
        confirmed=len(queues["confirmed"]),
        cancelled=len(queues["cancelled"]),
        conflicts=sum(row.conflict_count > 0 for row in rows),
    )
    return RequestList(counts=counts, requests=queues[queue])
