"""Staffing manager workspace and human proposal review."""

from datetime import date

from fastapi import APIRouter, HTTPException

from app import access, ai, db, decisions, flow, matching, planning, requests_data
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
    """Rank profiles and show the daily capacity available for this line."""
    with db.connect() as conn:
        access.require_role(conn, user_id, "staffing_manager")
        return matching.candidates(conn, line_id, include_remote, start, end)


@router.post("/lines/{line_id}/options")
def draft_staffing_options(
    line_id: int, user_id: UserId, include_remote: bool = False, recommend: bool = True
) -> s.StaffingOptions:
    """Calculate feasible teams, then request an optional evidence-backed recommendation."""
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
        options = matching.options(conn, line_id, include_remote)
        if not options:
            raise HTTPException(409, "No available candidates. Review the dates, region or skills.")
        meta = None
        if recommend:
            options, meta = ai.recommend(conn, request, line_id, options)
        payload = {
            "line_id": line_id,
            "include_remote": include_remote,
            "options": [o.model_dump(mode="json") for o in options],
        }
        pid = flow.save(conn, rid, user_id, "options", payload, version)
        return s.StaffingOptions(proposal_id=pid, options=options, ai=meta)


@router.post("/requests/{request_id}/question-draft")
def draft_question(request_id: int, user_id: UserId) -> s.DraftText:
    """Suggest a question from the fields that the backend knows are missing."""
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        lines = requests_data.detail(conn, request_id).lines
        needs = [
            f"{line.label} ({', '.join(line.missing_fields)})"
            for line in lines
            if line.missing_fields
        ]
        text = "Could you clarify " + (" and ".join(needs) or "the staffing constraints") + "?"
        return s.DraftText(text=text, ai=None)


@router.post("/requests/{request_id}/questions")
def ask_question(request_id: int, body: s.TextIn, user_id: UserId) -> s.RequestStatusChange:
    """Ask the account lead to complete the request before staffing starts."""
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        if flow.lock_request(conn, request_id) not in {"needs_info", "ready_to_staff", "submitted"}:
            raise HTTPException(409, "Only unstaffed requests can be sent for clarification.")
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
        )
        return s.RequestStatusChange(request_id=request_id, status="needs_info")


@router.post("/requests/{request_id}/confirm")
def confirm_request(request_id: int, user_id: UserId) -> s.RequestStatusChange:
    """Confirm all pending lines together, unless someone has become unavailable."""
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        return decisions.confirm(conn, request_id, user_id)


@router.post("/requests/{request_id}/conflict-fix")
def draft_conflict_fix(request_id: int, user_id: UserId) -> s.ConflictFixDraft:
    """Find a replacement for one conflicting period at a time."""
    with db.connect() as conn:
        access.request_role(conn, user_id, request_id, "staffing_manager")
        version = flow.version(conn, request_id)
        payload = planning.propose_fix(conn, requests_data.detail(conn, request_id))
        pid = flow.save(conn, request_id, user_id, "fix", payload, version)
        return s.ConflictFixDraft(proposal_id=pid, ai=None, **payload)


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: int, body: s.ApplyProposalIn, user_id: UserId) -> s.ProposalOutcome:
    """Apply the exact reviewed proposal once."""
    with db.connect() as conn:
        return decisions.decide(conn, proposal_id, user_id, True, body.option_key)


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int, user_id: UserId) -> s.ProposalOutcome:
    """Discard a pending proposal and keep the current plan intact."""
    with db.connect() as conn:
        return decisions.decide(conn, proposal_id, user_id, False)
