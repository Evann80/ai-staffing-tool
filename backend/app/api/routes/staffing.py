"""Staffing: what the Staffing Manager does on a request, and how proposals are applied."""

from datetime import date

from fastapi import APIRouter

from app.api import examples
from app.api.identity import UserId
from app.api.schemas import (
    ApplyProposalIn,
    CandidateList,
    ConflictFixDraft,
    DraftText,
    ProposalOutcome,
    RequestStatusChange,
    StaffingOptions,
    TextIn,
)

router = APIRouter(tags=["staffing"])


@router.get("/lines/{line_id}/candidates")
def list_candidates(
    line_id: int,
    user_id: UserId,
    include_remote: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> CandidateList:
    """Rank the people who could staff a line. No model involved: score and dates are code.

    Args:
        line_id: Id of the line.
        user_id: Id of the calling user. Staffing Manager only.
        include_remote: Also list matching people from other regions.
        start: First day to look at. Defaults to the start of the line. Used to find a
            replacement for the part of a line that is in conflict.
        end: Last day to look at. Defaults to the end of the line.

    Returns:
        The candidates, best score first, each with an availability bar over the period.
    """
    return examples.CANDIDATES


@router.post("/lines/{line_id}/options")
def draft_staffing_options(line_id: int, user_id: UserId) -> StaffingOptions:
    """Compose two or three ways to staff a line and explain each one (model call).

    The model works from candidates and availability computed by code, and the coverage of
    each option is computed again by code. Nothing is written until an option is applied
    with `POST /proposals/{proposal_id}/apply`.

    Args:
        line_id: Id of the line.
        user_id: Id of the calling user. Staffing Manager only.

    Returns:
        A proposal holding the options.
    """
    return examples.STAFFING_OPTIONS


@router.post("/requests/{request_id}/question-draft")
def draft_question(request_id: int, user_id: UserId) -> DraftText:
    """Word the question to ask the account lead about the missing fields (model call).

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. Staffing Manager only.

    Returns:
        A question the Staffing Manager can edit before sending.
    """
    return examples.QUESTION_DRAFT


@router.post("/requests/{request_id}/questions")
def ask_question(request_id: int, body: TextIn, user_id: UserId) -> RequestStatusChange:
    """Send a question to the account lead. The request moves to `needs_info`.

    Args:
        request_id: Id of the request.
        body: The question, as edited by the Staffing Manager.
        user_id: Id of the calling user. Staffing Manager only.

    Returns:
        The status of the request after the question.
    """
    return RequestStatusChange(request_id=request_id, status="needs_info")


@router.post("/requests/{request_id}/confirm")
def confirm_request(request_id: int, user_id: UserId) -> RequestStatusChange:
    """Confirm the proposed assignments of a request, in one transaction.

    Refused while an assignment double-books someone.

    Args:
        request_id: Id of the request, which must be `proposed`.
        user_id: Id of the calling user. Staffing Manager only.

    Returns:
        The request, now `confirmed`.
    """
    return RequestStatusChange(request_id=request_id, status="confirmed")


@router.post("/requests/{request_id}/conflict-fix")
def draft_conflict_fix(request_id: int, user_id: UserId) -> ConflictFixDraft:
    """Propose how to resolve the conflicts of a request (model call).

    Only the part in conflict changes. The conflicts and the replacement candidates are
    computed by code.

    Args:
        request_id: Id of the request.
        user_id: Id of the calling user. Staffing Manager only.

    Returns:
        A proposal with the changes and the reason, to apply like any other proposal.
    """
    return examples.CONFLICT_FIX


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: int, body: ApplyProposalIn, user_id: UserId) -> ProposalOutcome:
    """Apply a proposal written by a model: the click that approves a write.

    It is the only way a model output reaches the business tables. The proposal is checked
    again, then applied in one transaction with its event:

    - staffing options: the chosen option becomes proposed assignments, and the request
      moves to `proposed`;
    - change of plan: the lines change, and a confirmed request moves back to `proposed`;
    - conflict fix: the assignments change, and the request stays `proposed`.

    Args:
        proposal_id: Id of the proposal.
        body: The option chosen, for a proposal that holds several.
        user_id: Id of the calling user. The account lead for a change of plan, the
            Staffing Manager for the others.

    Returns:
        The outcome, and the status of the request afterwards.
    """
    return ProposalOutcome(
        proposal_id=proposal_id, outcome="applied", request_id=105, status="proposed"
    )


@router.post("/proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: int, user_id: UserId) -> ProposalOutcome:
    """Discard a proposal. Nothing else changes.

    Args:
        proposal_id: Id of the proposal.
        user_id: Id of the calling user. Whoever could have applied it.

    Returns:
        The outcome, and the unchanged status of the request.
    """
    return ProposalOutcome(
        proposal_id=proposal_id, outcome="rejected", request_id=105, status="confirmed"
    )
