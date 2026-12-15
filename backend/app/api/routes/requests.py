"""Staffing request queues, request pages and account lead actions."""

from fastapi import APIRouter, BackgroundTasks, HTTPException

from app import access, ai, concessions, db, request_actions, requests_data, suggestions, triage
from app.api.identity import UserId
from app.api.schemas import (
    AnswerDraft,
    AnswerIn,
    NewRequestIn,
    Queue,
    QueueTriage,
    RequestDetail,
    RequestList,
    RequestStatusChange,
    TextIn,
)

router = APIRouter(tags=["requests"])


@router.get("/requests")
def list_requests(user_id: UserId, queue: Queue = "open") -> RequestList:
    """List a queue with counters for every queue visible to this user.

    Args:
        user_id: Account lead or staffing manager.
        queue: Selected tab. Open includes every request still being processed.

    Returns:
        The counters and requests, newest first for leads and by start date for managers.

    Raises:
        HTTPException: If the caller cannot access the request queues.
    """
    with db.connect() as conn:
        role = access.require_role(conn, user_id, "account_lead", "staffing_manager")
        owner_id = user_id if role == "account_lead" else None
        return requests_data.list_requests(conn, owner_id, queue)


@router.get("/queue/triage")
def triage_queue(user_id: UserId) -> QueueTriage:
    """Tell which open requests can be booked in full and which need a decision.

    The queue loads without waiting for this calculation, which runs the solver on every
    line still to staff.

    Args:
        user_id: Staffing manager reading the queue.

    Returns:
        Request ids by next step, computed from current bookings and leave.

    Raises:
        HTTPException: If the caller is not a staffing manager.
    """
    # The queue and the solver must read the same bookings.
    with db.connect(snapshot=True) as conn:
        access.require_role(conn, user_id, "staffing_manager")
        return triage.triage(conn)


@router.post("/requests", status_code=201)
def create_request(
    tasks: BackgroundTasks, body: NewRequestIn, user_id: UserId
) -> RequestStatusChange:
    """Submit a request with the lines checked by its account lead.

    Args:
        tasks: Prepare suggestions after a complete submission.
        body: Reviewed title, original text, customer, engagement and lines.
        user_id: Account lead responsible for the customer.

    Returns:
        New request id and status, depending on any remaining missing fields.

    Raises:
        HTTPException: If the caller lacks access or the engagement or lines are invalid.
    """
    with db.connect() as conn:
        access.require_role(conn, user_id, "account_lead")
        result = request_actions.create(conn, user_id, body)
        suggestions.schedule(conn, tasks, result)
        return result


@router.get("/requests/{request_id}")
def get_request(request_id: int, user_id: UserId) -> RequestDetail:
    """Read the request, its staffing coverage and its history.

    Args:
        request_id: Request to read.
        user_id: The customer's account lead or a staffing manager.

    Returns:
        Request with its lines, assignments, uncovered periods, conflicts and events.
        A line with a concession says whether the people behind it are still available.

    Raises:
        HTTPException: If the request is missing or the caller cannot view it.
    """
    # Assignments and the event used to confirm them come from separate queries.
    with db.connect(snapshot=True) as conn:
        access.request_role(conn, user_id, request_id, "account_lead", "staffing_manager")
        request = requests_data.detail(conn, request_id)
        concessions.check_availability(conn, request)
        return request


@router.post("/requests/{request_id}/answers/draft", response_model_exclude_unset=True)
def draft_answer(request_id: int, body: TextIn, user_id: UserId) -> AnswerDraft:
    """Detect structured line updates implied by an account lead's reply before approval.

    Args:
        request_id: Request awaiting information.
        body: Free-text reply typed by the account lead.
        user_id: The customer's account lead.

    Returns:
        Proposed line updates and diffs when the reply implies changes, or empty lists
        when it implies none, and whether the lead will answer later. Each line carries
        only the fields that change, so that it can be sent back as the answer.

    Raises:
        HTTPException: If access is denied or the request is not awaiting information.
    """
    with db.connect(snapshot=True) as conn:
        access.request_role(conn, user_id, request_id, "account_lead")
        detail = requests_data.detail(conn, request_id)
        if detail.status != "needs_info":
            raise HTTPException(409, "This request is not awaiting information.")
        today = access.today(conn)
        contract = (
            (detail.contract.start_date, detail.contract.end_date)
            if detail.contract and detail.contract.start_date and detail.contract.end_date
            else None
        )
        return ai.answer_draft(conn, detail, body.text, today, contract)


@router.post("/requests/{request_id}/answers")
def answer_question(
    tasks: BackgroundTasks, request_id: int, body: AnswerIn, user_id: UserId
) -> RequestStatusChange:
    """Answer a question by completing one or more lines in one transaction.

    Args:
        tasks: Prepare suggestions once no fields are missing.
        request_id: Request awaiting information.
        body: Fields completed on each line and an optional note.
        user_id: The customer's account lead.

    Returns:
        Status of the request after the answer.

    Raises:
        HTTPException: If the request is inaccessible, no longer awaiting information
            or the answer contains invalid edits.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "account_lead")
        result = request_actions.answer(conn, request_id, user_id, body)
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/requests/{request_id}/cancel")
def cancel_request(request_id: int, user_id: UserId) -> RequestStatusChange:
    """Cancel a request and release its assignments.

    Args:
        request_id: Request to cancel.
        user_id: The customer's account lead or a staffing manager.

    Returns:
        The request id and cancelled status.

    Raises:
        HTTPException: If the request is inaccessible or already cancelled.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "account_lead", "staffing_manager")
        return request_actions.cancel(conn, request_id, user_id)
