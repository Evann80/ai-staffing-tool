"""Staffing requests: lists, the request page, and what the account lead can do."""

from fastapi import APIRouter

from app.api import examples
from app.api.identity import UserId
from app.api.schemas import (
    AiCall,
    Analysis,
    AnalyzeIn,
    AnswerIn,
    DraftText,
    NewRequestIn,
    PlanChangeDraft,
    Queue,
    RequestDetail,
    RequestList,
    RequestStatusChange,
    TextIn,
)

router = APIRouter(tags=["requests"])


@router.get("/requests")
def list_requests(user_id: UserId, queue: Queue = "open") -> RequestList:
    """List the requests of one queue, with the counters of every queue.

    An account lead only sees the requests of their own customers. They are sorted by
    creation date, most recent first, for an account lead, and by start date for the
    other roles.

    Args:
        user_id: Id of the calling user. Account lead and Staffing Manager.
        queue: Which requests to return. `open` is every request still being processed.

    Returns:
        The counters and the requests.
    """
    return examples.REQUEST_LIST


@router.post("/requests/analyze")
def analyze_request(body: AnalyzeIn, user_id: UserId) -> Analysis:
    """Turn the free text of a request into structured lines (model call).

    The model splits the text into lines and maps the words to the official skills. Code
    then decides which fields are missing, and the model words the question to ask.
    Nothing is saved except the audit of the model call.

    Args:
        body: The customer, the type of work and the text typed by the account lead.
        user_id: Id of the calling user. Account lead only.

    Returns:
        A title and the draft lines, to be checked before submitting.
    """
    return examples.ANALYSIS


@router.post("/requests", status_code=201)
def create_request(body: NewRequestIn, user_id: UserId) -> RequestStatusChange:
    """Submit a request with its lines.

    Code decides the status: `needs_info` when a required field is missing on a line,
    `ready_to_staff` otherwise.

    Args:
        body: The request as checked by the account lead.
        user_id: Id of the calling user. Account lead only.

    Returns:
        The id of the new request and its status.
    """
    return RequestStatusChange(request_id=105, status="needs_info")


@router.get("/requests/{request_id}")
def get_request(request_id: int, user_id: UserId) -> RequestDetail:
    """Give everything the request page shows.

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. An account lead can only open the requests of
            their own customers.

    Returns:
        The request with its lines, assignments, uncovered periods, conflicts and events.
    """
    if request_id == examples.CORWEN_REQUEST_ID:
        return examples.CORWEN_DETAIL
    return examples.ORVANE_DETAIL


@router.post("/requests/{request_id}/answers")
def answer_question(request_id: int, body: AnswerIn, user_id: UserId) -> RequestStatusChange:
    """Answer the question of the Staffing Manager by completing lines.

    One answer is one event and one transaction, even when it completes several lines.
    The status is computed again afterwards.

    Args:
        request_id: Id of the request.
        body: The fields completed on each line, and a note.
        user_id: Id of the calling user. Account lead only.

    Returns:
        The status of the request after the answer.
    """
    return RequestStatusChange(request_id=request_id, status="ready_to_staff")


@router.post("/requests/{request_id}/cancel")
def cancel_request(request_id: int, user_id: UserId) -> RequestStatusChange:
    """Cancel a request and release its assignments.

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. Account lead and Staffing Manager.

    Returns:
        The request, now `cancelled`.
    """
    return RequestStatusChange(request_id=request_id, status="cancelled")


@router.post("/requests/{request_id}/plan-change")
def draft_plan_change(request_id: int, body: TextIn, user_id: UserId) -> PlanChangeDraft:
    """Read a change of plan written in plain language (model call).

    The model turns the text into field changes on the lines. Nothing changes until the
    account lead applies the proposal with `POST /proposals/{proposal_id}/apply`.

    Args:
        request_id: Id of the request.
        body: The change of plan, as typed.
        user_id: Id of the calling user. Account lead only.

    Returns:
        A proposal with the list of field changes to confirm.
    """
    return examples.PLAN_CHANGE_DRAFT


@router.post("/requests/{request_id}/gap-explanation")
def explain_gap(request_id: int, user_id: UserId) -> DraftText:
    """Explain in one sentence what is not covered on a request (model call).

    The uncovered periods are computed by code. The model only words them.

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. Account lead and Staffing Manager.

    Returns:
        The sentence shown under the staffing badge.
    """
    return examples.GAP_EXPLANATION


@router.get("/requests/{request_id}/ai-calls")
def list_ai_calls(request_id: int, user_id: UserId) -> list[AiCall]:
    """List the model calls made for a request, for the "What the AI did" panel.

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. Any role.

    Returns:
        The calls, oldest first, with model, latency and token counts.
    """
    return examples.AI_CALLS
