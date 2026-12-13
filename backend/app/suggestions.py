"""Prepare versioned staffing options for managers without reserving anyone."""

import logging
from collections import defaultdict

from fastapi import BackgroundTasks, HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

from app import ai, db, flow, matching, requests_data
from app.api import schemas as s

logger = logging.getLogger(__name__)


def build(
    conn: Connection, request: s.RequestDetail, line_id: int, include_remote: bool, recommend: bool
) -> dict:
    """Build the same review payload for automatic suggestions and manual refreshes.

    Args:
        conn: Connection for matching and profile evidence.
        request: Request containing the line.
        line_id: Need to staff.
        include_remote: Explicit manager override of the line's region policy.
        recommend: Ask Mistral to rank the feasible options.

    Returns:
        JSON-ready proposal with the model attribution when ranking succeeded.
    """
    options = matching.options(conn, line_id, include_remote)
    meta = None
    if options and recommend:
        options, meta = ai.recommend(conn, request, line_id, options)
    return {
        "line_id": line_id,
        "include_remote": include_remote,
        "options": [option.model_dump(mode="json") for option in options],
        "ai": meta.model_dump() if meta else None,
    }


def schedule(
    conn: Connection, tasks: BackgroundTasks, result: s.RequestStatusChange | s.ProposalOutcome
) -> None:
    """Schedule one calculation per complete, unstaffed line for all managers.

    A staged team changes the request version and the capacity available to sibling
    lines. Only prepare the remaining needs, using the new version.

    Args:
        conn: Transaction recording the event that triggered the suggestions.
        tasks: FastAPI tasks run after the transaction commits and the response is sent.
        result: Outcome of submission, clarification or proposal approval.
    """
    if result.status not in {"needs_info", "ready_to_staff", "proposed"}:
        return
    rid = result.request_id
    request = requests_data.detail(conn, rid)
    event = max(request.events, key=lambda item: item.event_id)
    # Discussion advances the version, but only field edits warrant a new ranking.
    if request.pending_question or (event.type == "question_answered" and not event.diff):
        return
    line_ids = [
        line.line_id for line in request.lines if not line.missing_fields and not line.assignments
    ]
    if not line_ids:
        return
    rows = conn.execute(
        """INSERT INTO proposals(request_id, user_id, kind, event_id, payload)
           SELECT request_id, user_id, 'options', %s,
                  jsonb_build_object('line_id', line_id, 'options', '[]'::jsonb,
                                     'generating_until', now() + interval '1 minute')
           FROM request_lines CROSS JOIN users
           WHERE line_id=ANY(%s) AND role='staffing_manager'
           ORDER BY line_id
           RETURNING (payload->>'line_id')::int, proposal_id""",
        (event.event_id, line_ids),
    )
    previews = defaultdict(list)
    for line_id, proposal_id in rows:
        previews[line_id].append(proposal_id)
    for line_id, ids in previews.items():
        tasks.add_task(_prepare, rid, event.event_id, line_id, ids)


def _prepare(request_id: int, version: int, line_id: int, ids: list[int]) -> None:
    """Fill one line's previews without holding a transaction during inference.

    Args:
        request_id: Committed request.
        version: Triggering event, checked before and after generation.
        line_id: Need shared by all reviewers.
        ids: One pending proposal per manager.
    """
    try:
        with db.connect() as conn:
            conn.autocommit = True
            if flow.version(conn, request_id) != version:
                return
            request = requests_data.detail(conn, request_id)
            try:
                payload = build(conn, request, line_id, include_remote=False, recommend=True)
            except HTTPException as exc:
                # A complete line may still have no working days.
                if exc.status_code != 422:
                    raise
                payload = {"line_id": line_id, "options": [], "ai": None}
    except Exception:
        # Starlette stops subsequent tasks on unhandled errors. Keep other lines independent.
        logger.exception("Could not prepare staffing options for line %s", line_id)
        payload = {"line_id": line_id, "options": [], "ai": None, "issue": "failed"}

    # A failed query may have invalidated the original connection.
    try:
        with db.connect() as conn:
            conn.execute(
                """UPDATE proposals SET payload=%s
                   WHERE proposal_id=ANY(%s) AND status='pending'
                     AND event_id=(SELECT max(event_id) FROM request_events WHERE request_id=%s)""",
                (Jsonb(payload), ids, request_id),
            )
    except Exception:
        # If even this write fails, the stored deadline still frees the manager to retry.
        logger.exception("Could not save staffing options for line %s", line_id)


def is_current(conn: Connection, payload: dict) -> bool:
    """Check that the reviewed choices still represent the same allocations.

    Other requests and leave can change capacity without changing our event id.
    Mistral may reorder choices and rewrite their explanations, so compare by key.

    Args:
        conn: Connection reading the current commitments.
        payload: Saved options and the region policy used to generate them.

    Returns:
        Whether all teams still match, including dates and FTE per person.
    """
    current = matching.options(conn, payload["line_id"], payload.get("include_remote", False))
    saved = {opt["key"]: opt["assignments"] for opt in payload["options"]}
    return saved == {opt.key: opt.model_dump(mode="json")["assignments"] for opt in current}


def latest(conn: Connection, line_id: int, user_id: int) -> s.StaffingOptions | None:
    """Read the manager's latest pending options within the line's original scope.

    Args:
        conn: Connection authorized for the staffing workspace.
        line_id: Need selected in the workspace.
        user_id: Manager who can review this proposal.

    Returns:
        Preview with outdated teams hidden, or None if no pending preview
        belongs to the current request version.
    """
    row = conn.execute(
        """SELECT proposal_id, payload, (payload->>'generating_until')::timestamptz > now()
           FROM proposals p JOIN request_lines l USING(request_id)
           WHERE l.line_id=%s AND p.user_id=%s AND p.kind='options' AND p.status='pending'
             AND p.payload->>'line_id'=l.line_id::text
             AND NOT coalesce((p.payload->>'include_remote')::boolean, false)
             AND p.event_id=(SELECT max(event_id) FROM request_events WHERE request_id=p.request_id)
           ORDER BY proposal_id DESC LIMIT 1""",
        (line_id, user_id),
    ).fetchone()
    if not row:
        return None
    pid, payload, waiting = row
    # A restart can leave an interrupted preview, including older undated ones.
    if "generating_until" in payload or payload.get("generating"):
        return s.StaffingOptions(
            proposal_id=pid,
            ai=None,
            options=[],
            generating=bool(waiting),
            issue=None if waiting else "failed",
        )
    if payload["options"] and not is_current(conn, payload):
        return s.StaffingOptions(proposal_id=pid, ai=None, options=[], issue="stale")
    return s.StaffingOptions(
        proposal_id=pid,
        ai=payload.get("ai"),
        options=payload["options"],
        issue=payload.get("issue"),
    )
