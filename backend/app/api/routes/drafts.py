"""Model-assisted intake, reviewable plan changes and their audit metadata."""

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from app import access, ai, db, flow, planning, request_actions, requests_data
from app.api import schemas as s
from app.api.identity import UserId

router = APIRouter(tags=["requests"])


@router.post("/requests/analyze")
def analyze_request(body: s.AnalyzeIn, user_id: UserId) -> s.Analysis:
    """Extract editable staffing needs from the account lead's original message.

    Args:
        body: Message, customer and engagement details, including any delivery contract.
        user_id: Account lead responsible for the customer.

    Returns:
        A title and draft lines with source excerpts, missing fields and date warnings.
        The model call is audited before the lead submits a request.

    Raises:
        HTTPException: If access is denied, the engagement is invalid or the analysis fails.
    """
    with db.connect() as conn:
        role = access.require_role(conn, user_id, "account_lead")
        request_actions.require_customer(conn, user_id, role, body.customer_id)
        dates = request_actions.request_dates(
            conn, body.customer_id, body.engagement_type, body.contract_id
        )
        return ai.analyze(conn, body, dates.today, dates.contract)


@router.post("/requests/{request_id}/plan-change")
def draft_plan_change(
    request_id: int, body: s.TextIn | s.ManualPlanChange, user_id: UserId
) -> s.PlanChangeDraft:
    """Preview edits without changing live demand, contracts or reservations.

    Args:
        request_id: Request ready for staffing or already confirmed.
        body: Free-text instructions or manual edits to one line.
        user_id: Account lead responsible for the request.

    Returns:
        The saved proposal id, field changes, date warnings and any model attribution.

    Raises:
        HTTPException: If the request is inaccessible, another review is pending or
            the edits cannot be drafted or validated.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "account_lead")
        version = flow.version(conn, request_id)
        request = requests_data.detail(conn, request_id)
        if request.status not in {"ready_to_staff", "confirmed"}:
            raise HTTPException(409, "Finish the current review before changing the plan.")
        dates = request_actions.request_dates(
            conn,
            request.customer.customer_id,
            request.engagement_type,
            request.contract.contract_id if request.contract else None,
        )
        if isinstance(body, s.TextIn):
            text = body.text
            diff, meta = ai.plan_change(conn, request, text, dates.today, dates.contract)
        else:
            text = "Manual plan change"
            diff, meta = planning.manual_diff(request, body), None
        revised = planning.revised_lines(conn, request, diff)
        warning = request_actions.date_warnings(dates, (new for _, new in revised))
        payload = {"text": text, "diff": [d.model_dump() for d in diff]}
        pid = flow.save(conn, request_id, user_id, "plan", payload, version)
        return s.PlanChangeDraft(proposal_id=pid, diff=diff, ai=meta, warning=warning)


@router.post("/requests/{request_id}/gap-explanation")
def explain_gap(request_id: int, user_id: UserId) -> s.DraftText:
    """Summarize gaps in confirmed staffing on customer working days.

    Args:
        request_id: Request whose lines are checked for missing information and coverage.
        user_id: Customer's account lead or a staffing manager.

    Returns:
        A summary of incomplete lines and uncovered FTE by period, or "No open days."

    Raises:
        HTTPException: If the request is missing or the caller cannot view it.
    """
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "account_lead", "staffing_manager")
        request = requests_data.detail(conn, request_id)
        notes = []
        for line in request.lines:
            if line.missing_fields:
                notes.append(f"{line.label} needs more information.")
            for gap in line.uncovered:
                notes.append(
                    f"{line.label} needs {gap.fte:g} FTE from {gap.start_date} to {gap.end_date}."
                )
        return s.DraftText(text=" ".join(notes) or "No open days.", ai=None)


@router.get("/requests/{request_id}/ai-calls")
def list_ai_calls(request_id: int, user_id: UserId) -> list[s.AiCall]:
    """List model calls linked to the request in audit order.

    Args:
        request_id: Request whose audit records to read.
        user_id: Customer's account lead or a staffing manager.

    Returns:
        Purpose, model, timing, usage and outcome for each linked call. Calls made
        before the request had an id are absent.

    Raises:
        HTTPException: If the request is missing or the caller cannot view it.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        access.request_role(conn, user_id, request_id, "account_lead", "staffing_manager")
        rows = cur.execute(
            "SELECT * FROM ai_calls WHERE request_id=%s ORDER BY ai_call_id", (request_id,)
        )
        return [s.AiCall(**row) for row in rows]
