"""Apply human decisions on requests inside the caller's transaction."""

from collections.abc import Iterable

from fastapi import HTTPException
from psycopg import Connection

from app import access, flow
from app.api.schemas import (
    AnswerIn,
    EngagementType,
    LineIn,
    LineSkill,
    LineSkillIn,
    NewRequestIn,
    RequestStatus,
    RequestStatusChange,
)
from app.request_dates import RequestDates
from app.requests_data import detail, missing_fields


def require_customer(conn: Connection, user_id: int, role: str, customer_id: int) -> None:
    """Check that the caller may use this customer.

    Args:
        conn: Open database connection.
        user_id: Account selected in the demo user switcher.
        role: Role read from the database.
        customer_id: Customer whose contracts or requests are being accessed.

    Raises:
        HTTPException: 404 for an unknown customer, 403 for another lead's customer.
    """
    row = conn.execute(
        "SELECT account_lead_id FROM customers WHERE customer_id = %s", (customer_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Customer not found.")
    if role == "account_lead" and row[0] != user_id:
        raise HTTPException(403, "This customer belongs to another account lead.")


def request_dates(
    conn: Connection, customer_id: int, engagement: EngagementType, contract_id: int | None
) -> RequestDates:
    """Load the selected contract only after checking customer ownership.

    Args:
        conn: Open database connection.
        customer_id: Customer already authorized by the caller.
        engagement: Delivery or pre-sales work.
        contract_id: Contract selected for delivery, absent for pre-sales.

    Returns:
        The same reference day and contract bounds for analysis, entry and changes.

    Raises:
        HTTPException: 422 if the contract does not match the engagement or customer.
    """
    today = access.today(conn)
    if engagement == "pre_sales":
        if contract_id is not None:
            raise HTTPException(422, "Pre-sales work cannot have a contract.")
        return RequestDates(today)

    contract = conn.execute(
        "SELECT start_date, end_date FROM contracts WHERE customer_id=%s AND contract_id=%s",
        (customer_id, contract_id),
    ).fetchone()
    if not contract:
        raise HTTPException(422, "Select a delivery contract for this customer.")
    return RequestDates(today, contract)


def date_warnings(dates: RequestDates, lines: Iterable[LineIn]) -> str | None:
    """Collect date warnings for human review, including manually edited lines.

    Args:
        dates: Reference day and optional contract.
        lines: Staffing needs being submitted or changed.

    Returns:
        Warnings labelled by line, or None when no dates need review.
    """
    notes = []
    for line in lines:
        warning = dates.warning(line.start_date, line.end_date)
        if warning:
            notes.append(f"{line.label} — {warning}")
    return " ".join(notes) or None


def validate_line(conn: Connection, line: LineIn) -> None:
    """Validate supplied values while allowing unknown fields.

    Args:
        conn: Open database connection.
        line: Complete input after merging any edits.

    Raises:
        HTTPException: 422 for a value that cannot be used for staffing.
    """
    if line.headcount is not None and line.headcount > 2_147_483_647:
        raise HTTPException(422, "Headcount exceeds the database integer limit.")
    if not line.label.strip():
        raise HTTPException(422, "Each line needs a label.")
    if line.start_date and line.end_date and line.end_date < line.start_date:
        raise HTTPException(422, "End date cannot be before start date.")
    dates = {day for day in (line.start_date, line.end_date) if day}
    if dates:
        count = conn.execute(
            "SELECT count(*) FROM calendar WHERE day = ANY(%s)", (list(dates),)
        ).fetchone()[0]
        if count != len(dates):
            raise HTTPException(422, "Line dates must be within the staffing calendar.")
    if line.fte is not None and round(line.fte, 3) != line.fte:
        raise HTTPException(422, "Use at most three decimal places for allocation.")
    if (
        line.region_code is not None
        and not conn.execute(
            "SELECT 1 FROM regions WHERE region_code = %s", (line.region_code,)
        ).fetchone()
    ):
        raise HTTPException(422, "Unknown region.")
    ids = [skill.skill_id for skill in line.skills]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "A line cannot list the same skill twice.")
    if ids:
        count = conn.execute(
            "SELECT count(*) FROM skills WHERE skill_id = ANY(%s)", (ids,)
        ).fetchone()[0]
        if count != len(ids):
            raise HTTPException(422, "Unknown skill.")


def _named_skills(conn: Connection, skills: list[LineSkillIn]) -> list[LineSkill]:
    """Add the catalog names the history needs to the skills sent by a form.

    Args:
        conn: Connection used to read the catalog.
        skills: Skills already checked against the catalog.

    Returns:
        The same skills with their names.
    """
    names = dict(conn.execute("SELECT skill_id, name FROM skills"))
    return [LineSkill(name=names[skill.skill_id], **skill.model_dump()) for skill in skills]


def _save_skills(conn: Connection, line_id: int, line: LineIn) -> None:
    """Insert the selected skills of a line.

    Args:
        conn: Open database connection.
        line_id: Line being created or completed.
        line: Validated input with the official skill ids.
    """
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO line_skills (line_id, skill_id, required, min_level)
            VALUES (%s, %s, %s, %s)
            """,
            [(line_id, s.skill_id, s.required, s.min_level) for s in line.skills],
        )


def _submission_status(lines: Iterable[LineIn]) -> RequestStatus:
    """Apply the same completeness rule at submission and after an answer.

    Args:
        lines: All the request lines, including any left unchanged.

    Returns:
        The next status for the account lead or staffing manager.
    """
    if any(missing_fields(line) for line in lines):
        return "needs_info"
    return "ready_to_staff"


def create(conn: Connection, user_id: int, body: NewRequestIn) -> RequestStatusChange:
    """Submit a request for a customer owned by this account lead.

    Args:
        conn: Open database connection.
        user_id: Authorized account lead.
        body: Human-reviewed input.

    Returns:
        Created request id and computed status.

    Raises:
        HTTPException: If the customer, contract or request fields are invalid.
    """
    require_customer(conn, user_id, "account_lead", body.customer_id)
    if not body.title.strip() or not body.raw_text.strip():
        raise HTTPException(422, "Enter a request title and description.")
    dates = request_dates(conn, body.customer_id, body.engagement_type, body.contract_id)

    for line in body.lines:
        validate_line(conn, line)
    status = _submission_status(body.lines)
    request_id = conn.execute(
        """
        INSERT INTO staffing_requests
            (customer_id, contract_id, engagement_type, requested_by, title, raw_text, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING request_id
        """,
        (
            body.customer_id,
            body.contract_id,
            body.engagement_type,
            user_id,
            body.title.strip(),
            body.raw_text,
            status,
        ),
    ).fetchone()[0]
    for line in body.lines:
        line_id = conn.execute(
            """
            INSERT INTO request_lines
                (request_id, label, headcount, fte, start_date, end_date, region_code, remote_ok)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING line_id
            """,
            (
                request_id,
                line.label.strip(),
                line.headcount,
                line.fte,
                line.start_date,
                line.end_date,
                line.region_code,
                line.remote_ok,
            ),
        ).fetchone()[0]
        _save_skills(conn, line_id, line)
    flow.record(conn, request_id, user_id, "submitted", "Submitted the request")
    return RequestStatusChange(
        request_id=request_id, status=status, warning=date_warnings(dates, body.lines)
    )


def answer(conn: Connection, request_id: int, user_id: int, body: AnswerIn) -> RequestStatusChange:
    """Apply a single answer across the request and record just the changed fields.

    A note that only postpones the answer is recorded without closing the question.

    Args:
        conn: Open database connection.
        request_id: Authorized request to complete.
        user_id: Account lead answering the question.
        body: Partial line edits and optional note, which may announce a later answer.

    Returns:
        Status after rechecking every line.

    Raises:
        HTTPException: 409 for a stale answer, 422 for invalid edits.
    """
    current_status = flow.lock_request(conn, request_id)
    if current_status != "needs_info" and not (
        current_status == "ready_to_staff" and not body.lines
    ):
        raise HTTPException(409, "This request is not awaiting information.")
    current = detail(conn, request_id)
    lines = {line.line_id: LineIn.model_validate(line.model_dump()) for line in current.lines}
    skills = {line.line_id: line.skills for line in current.lines}
    edits = {}
    diff = []
    for edit in body.lines:
        if edit.line_id not in lines or edit.line_id in edits:
            raise HTTPException(422, "Each line must belong to this request and appear once.")
        original = lines[edit.line_id]
        changes = edit.model_dump(exclude_unset=True, exclude={"line_id"})
        updated = LineIn.model_validate({**original.model_dump(), **changes})
        validate_line(conn, updated)
        for field in changes:
            if field == "skills":
                named = _named_skills(conn, updated.skills)
                changed = flow.skill_changes(
                    edit.line_id, original.label, skills[edit.line_id], named
                )
                diff.extend(change.model_dump() for change in changed)
                continue
            before = getattr(original, field)
            after = getattr(updated, field)
            if before != after:
                diff.append(
                    {
                        "line_id": edit.line_id,
                        "line_label": original.label,
                        "field": field,
                        "before": flow.diff_text(before),
                        "after": flow.diff_text(after),
                    }
                )
        edits[edit.line_id] = updated
    note = (body.note or "").strip() or None
    if not note and not diff:
        raise HTTPException(422, "Add a note or complete at least one field.")
    if body.keep_open and not diff and current_status == "needs_info":
        flow.record(conn, request_id, user_id, "answer_pending", "Will answer later", text=note)
        return RequestStatusChange(request_id=request_id, status="needs_info")

    for line_id, line in edits.items():
        conn.execute(
            """
            UPDATE request_lines
            SET headcount = %s, fte = %s, start_date = %s, end_date = %s, region_code = %s,
                remote_ok = %s
            WHERE request_id = %s AND line_id = %s
            """,
            (
                line.headcount,
                line.fte,
                line.start_date,
                line.end_date,
                line.region_code,
                line.remote_ok,
                request_id,
                line_id,
            ),
        )
        if line.skills != lines[line_id].skills:
            conn.execute("DELETE FROM line_skills WHERE line_id = %s", (line_id,))
            _save_skills(conn, line_id, line)
    lines.update(edits)
    status = _submission_status(lines.values())
    conn.execute(
        "UPDATE staffing_requests SET status = %s WHERE request_id = %s", (status, request_id)
    )
    flow.record(
        conn,
        request_id,
        user_id,
        "question_answered",
        "Added a follow-up note" if current_status == "ready_to_staff" else "Answered the question",
        text=note,
        diff=diff,
    )
    return RequestStatusChange(request_id=request_id, status=status)


def cancel(conn: Connection, request_id: int, user_id: int) -> RequestStatusChange:
    """End a request and invalidate all unapproved work on it.

    Args:
        conn: Open database connection.
        request_id: Authorized request to cancel.
        user_id: Account lead or manager cancelling the request.

    Returns:
        Cancelled request id and status.

    Raises:
        HTTPException: 409 if already cancelled.
    """
    flow.lock_request(conn, request_id)
    conn.execute(
        "UPDATE staffing_requests SET status = 'cancelled' WHERE request_id = %s", (request_id,)
    )
    conn.execute(
        """
        UPDATE assignments a SET status = 'released'
        FROM request_lines l
        WHERE l.line_id = a.line_id AND l.request_id = %s
          AND a.status IN ('confirmed', 'proposed')
        """,
        (request_id,),
    )
    conn.execute(
        "UPDATE proposals SET status = 'rejected' WHERE request_id = %s AND status = 'pending'",
        (request_id,),
    )
    flow.record(conn, request_id, user_id, "cancelled", "Cancelled the request")
    return RequestStatusChange(request_id=request_id, status="cancelled")
