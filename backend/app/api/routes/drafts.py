"""Model-assisted intake, reviewable plan changes and their audit metadata."""

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from app import access, ai, db, flow, planning, request_actions, requests_data
from app.api import schemas as s
from app.api.identity import UserId

router = APIRouter(tags=["requests"])


@router.post("/requests/analyze")
def analyze_request(body: s.AnalyzeIn, user_id: UserId) -> s.Analysis:
    """Extract editable staffing needs from the account lead's original message."""
    with db.connect() as conn:
        role = access.require_role(conn, user_id, "account_lead")
        request_actions.require_customer(conn, user_id, role, body.customer_id)
        if (
            body.contract_id is not None
            and not conn.execute(
                "SELECT 1 FROM contracts WHERE customer_id=%s AND contract_id=%s",
                (body.customer_id, body.contract_id),
            ).fetchone()
        ):
            raise HTTPException(422, "Choose a contract for this customer.")
        return ai.analyze(conn, body, access.today(conn))


@router.post("/requests/{request_id}/plan-change")
def draft_plan_change(
    request_id: int, body: s.TextIn | s.ManualPlanChange, user_id: UserId
) -> s.PlanChangeDraft:
    """Preview edits without changing live demand, contracts or reservations."""
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "account_lead")
        version = flow.version(conn, request_id)
        request = requests_data.detail(conn, request_id)
        if request.status not in {"ready_to_staff", "confirmed"}:
            raise HTTPException(409, "Finish the current review before changing the plan.")
        if isinstance(body, s.TextIn):
            text = body.text
            diff, meta = ai.plan_change(conn, request, text, access.today(conn))
        else:
            text = "Manual plan change"
            diff, meta = planning.manual_diff(request, body), None
        revised = planning.revised_lines(conn, request, diff)
        warning = None
        if request.contract:
            end = conn.execute(
                "SELECT end_date FROM contracts WHERE contract_id=%s",
                (request.contract.contract_id,),
            ).fetchone()[0]
            if any(new.end_date and new.end_date > end for _, new in revised):
                warning = f"Delivery extends past {end}. Review the contract separately."
        payload = {"text": text, "diff": [d.model_dump() for d in diff]}
        pid = flow.save(conn, request_id, user_id, "plan", payload, version)
        return s.PlanChangeDraft(proposal_id=pid, diff=diff, ai=meta, warning=warning)


@router.post("/requests/{request_id}/gap-explanation")
def explain_gap(request_id: int, user_id: UserId) -> s.DraftText:
    """Report exact uncovered intervals without invoking a model for arithmetic."""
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
    """Show timings and usage without prompts, private biographies or model reasoning."""
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        access.request_role(conn, user_id, request_id, "account_lead", "staffing_manager")
        rows = cur.execute(
            "SELECT * FROM ai_calls WHERE request_id=%s ORDER BY ai_call_id", (request_id,)
        )
        return [s.AiCall(**row) for row in rows]
