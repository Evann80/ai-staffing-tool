"""Prepare versioned teams and conflict fixes without reserving anyone."""

import logging
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import BackgroundTasks, HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb

from app import ai, concessions, db, flow, matching, planning, requests_data
from app.ai.fixes import FixAdvice, choose_replacement
from app.api import schemas as s

logger = logging.getLogger(__name__)
# Events that edit the demand of a line, so its teams must be searched again.
DEMAND_EDITS = {"plan_changed", "concession_accepted", "concession_reverted"}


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
        JSON-ready proposal with the model attribution when ranking succeeded. When
        the line's own policy yields no team, it carries the alternatives instead.
    """
    options = matching.options(conn, line_id, include_remote)
    meta = None
    alternatives = None
    if options and recommend:
        options, meta = ai.recommend(conn, request, line_id, options)
    elif not options and not include_remote:
        alternatives = _alternatives(conn, request, line_id, recommend)
    return {
        "line_id": line_id,
        "include_remote": include_remote,
        "options": [option.model_dump(mode="json") for option in options],
        "ai": meta.model_dump() if meta else None,
        "alternatives": alternatives,
    }


def _alternatives(conn: Connection, request: s.RequestDetail, line_id: int, advise: bool) -> dict:
    """Compute what to put to the account lead when nobody fits, with Mistral's advice.

    This is where a manager needs help most, so the advice is asked without a click.
    The computed variants stay usable when the model is missing, slow or wrong.

    Args:
        conn: Connection for the solver and the biographies.
        request: Request containing the line.
        line_id: Line nobody can staff as requested.
        advise: Ask Mistral which variant the profiles support.

    Returns:
        JSON-ready alternatives, with the reason when no advice is attached.
    """
    line = next(line for line in request.lines if line.line_id == line_id)
    found = concessions.find(conn, request, line)
    # What the account lead just declined is not recommended again.
    declined = (
        line.concession.variant_id
        if line.concession and line.concession.status == "declined"
        else None
    )
    undecided = [variant for variant in found.variants if variant.variant_id != declined]
    if advise and undecided:
        try:
            found.advice = ai.advise(conn, request, line, undecided)
        except HTTPException as exc:
            found.advice_issue = str(exc.detail)
    elif advise and found.variants:
        found.advice_issue = "The account lead declined the only alternative."
    return found.model_dump(mode="json")


def schedule(
    conn: Connection, tasks: BackgroundTasks, result: s.RequestStatusChange | s.ProposalOutcome
) -> None:
    """Schedule shared previews for the first conflict and complete, unstaffed lines.

    Each proposed team changes the request version. Handle the first remaining
    conflict before starting any slower recommendations on unstaffed lines.

    Args:
        conn: Transaction recording the event that triggered the suggestions.
        tasks: FastAPI tasks run after the transaction commits and the response is sent.
        result: Outcome of submission, clarification or proposal approval.
    """
    if result.status not in {"needs_info", "ready_to_staff", "proposed", "confirmed"}:
        return
    rid = result.request_id
    request = requests_data.detail(conn, rid)
    event = max(request.events, key=lambda item: item.event_id)
    # Editing an open line refreshes its options even when the rest stays confirmed.
    if result.status == "confirmed" and event.type not in DEMAND_EDITS:
        return
    # Discussion advances the version, but only field edits warrant a new ranking.
    if request.pending_question or (event.type == "question_answered" and not event.diff):
        return
    if request.conflicts:
        rows = conn.execute(
            """INSERT INTO proposals(request_id, user_id, kind, event_id, payload)
               SELECT %s, user_id, 'fix', %s,
                      jsonb_build_object('generating_until', now() + interval '1 minute')
               FROM users WHERE role='staffing_manager'
               RETURNING proposal_id""",
            (rid, event.event_id),
        )
        ids = [row[0] for row in rows]
        if ids:
            tasks.add_task(_prepare, rid, event.event_id, None, ids)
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


def _prepare(request_id: int, version: int, line_id: int | None, ids: list[int]) -> None:
    """Fill a shared preview without holding a transaction during inference.

    Args:
        request_id: Committed request.
        version: Triggering event, checked before and after generation.
        line_id: Line for staffing options, or None for the request's first conflict.
        ids: One pending proposal per manager.
    """
    try:
        with db.connect() as conn:
            if line_id is None:
                # Mistral is asked first, so the request is never locked during inference.
                _prepare_fix(conn, request_id, version, ids, _fix_advice(request_id, version))
                return

            # Team recommendations can wait on a model. Keep those outside a transaction.
            conn.autocommit = True
            if flow.version(conn, request_id) != version:
                return
            request = requests_data.detail(conn, request_id)
            try:
                payload = build(conn, request, line_id, include_remote=False, recommend=True)
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                # A complete line may still have no working days.
                payload = {"line_id": line_id, "options": [], "ai": None}
            _publish(conn, request_id, ids, payload)
    except Exception:
        # Starlette stops subsequent tasks on unhandled errors. Keep other lines independent.
        logger.exception("Could not prepare suggestions for request %s", request_id)
        payload = {"line_id": line_id, "options": [], "ai": None, "issue": "failed"}
        try:
            # A failed query may have invalidated the original connection.
            with db.connect() as conn:
                _publish(conn, request_id, ids, payload)
        except Exception:
            # If even this write fails, the stored deadline still frees the manager to retry.
            logger.exception("Could not save suggestions for request %s", request_id)


def _fix_advice(request_id: int, version: int | None) -> FixAdvice | None:
    """Ask Mistral to choose between eligible replacements, before any lock is taken.

    Auditing a model call inserts a row that references the request, which would wait
    on the request lock. The model therefore reads its own snapshot here, and the
    deterministic search rechecks its pick later, under the lock.

    Args:
        request_id: Request whose first conflict needs cover.
        version: Event that scheduled the search, or None to accept the current one.

    Returns:
        A verified pick, or None when the request moved on, nobody or only one person
        can cover the gap, or the model is unavailable or wrong.
    """
    try:
        with fix_snapshot() as conn:
            if version is not None and flow.version(conn, request_id) != version:
                return None
            request = requests_data.detail(conn, request_id)
            shortlist = planning.fix_shortlist(conn, request)
            return choose_replacement(
                conn, request, shortlist.line, shortlist.gap, shortlist.ranked, shortlist.adjacent
            )
    except HTTPException:
        return None


def _search_fix(conn: Connection, request: s.RequestDetail, advice: FixAdvice | None) -> dict:
    """Build the fix, preferring Mistral's pick when it is still eligible.

    Args:
        conn: Connection for the deterministic search.
        request: Current request with its conflicts.
        advice: Verified pick made before the lock, if any.

    Returns:
        The fix around the advised person, otherwise the deterministic one.

    Raises:
        HTTPException: 409 if there is no conflict or no one can cover the whole gap.
    """
    return (advice and planning.advised_fix(conn, request, advice)) or planning.propose_fix(
        conn, request
    )


def _prepare_fix(
    conn: Connection, request_id: int, version: int, ids: list[int], advice: FixAdvice | None
) -> None:
    """Hold the same request lock as manual retries through search and publication.

    Args:
        conn: Transaction for the deterministic search.
        request_id: Request whose first conflict needs cover.
        version: Event that scheduled this search.
        ids: Original pending previews, which may have expired or been replaced.
        advice: Mistral's verified pick, made before this lock, if any.
    """
    flow.lock_request(conn, request_id)
    if flow.version(conn, request_id) != version:
        return
    active = conn.execute(
        """SELECT 1 FROM proposals WHERE proposal_id=ANY(%s) AND status='pending'
             AND (payload->>'generating_until')::timestamptz > statement_timestamp()
           LIMIT 1""",
        (ids,),
    ).fetchone()
    if not active:
        return

    request = requests_data.detail(conn, request_id)
    try:
        payload = _search_fix(conn, request, advice) if request.conflicts else {"issue": "stale"}
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        payload = {"issue": "unavailable"}
    _publish(conn, request_id, ids, payload)


def _publish(conn: Connection, request_id: int, ids: list[int], payload: dict) -> None:
    """Fill only the pending previews for the current request version.

    Args:
        conn: Connection publishing the calculation or its failure.
        request_id: Request that triggered the task.
        ids: Proposals originally scheduled for the managers.
        payload: Shared result of the background task.
    """
    conn.execute(
        """UPDATE proposals SET payload=%s
           WHERE proposal_id=ANY(%s) AND status='pending' AND payload ? 'generating_until'
             AND event_id=(SELECT max(event_id) FROM request_events WHERE request_id=%s)""",
        (Jsonb(payload), ids, request_id),
    )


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


def alternatives_are_current(conn: Connection, request_id: int, payload: dict) -> bool:
    """Check that the saved alternatives still describe what the solver finds.

    Args:
        conn: Connection reading the current commitments.
        request_id: Request that owns the line.
        payload: Saved preview without any team.

    Returns:
        Whether the same variants, with the same projected teams, are still offered
        and the line is still blocked for the same reason.
    """
    request = requests_data.detail(conn, request_id)
    line = next(line for line in request.lines if line.line_id == payload["line_id"])
    try:
        current = concessions.find(conn, request, line)
    except HTTPException:
        return False
    saved = payload["alternatives"]
    current = current.model_dump(mode="json")
    return (current["blocker"], current["variants"]) == (saved["blocker"], saved["variants"])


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
        """SELECT proposal_id, payload, (payload->>'generating_until')::timestamptz > now(),
                  p.request_id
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
    pid, payload, waiting, request_id = row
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
    alternatives = payload.get("alternatives")
    if alternatives and not alternatives_are_current(conn, request_id, payload):
        return s.StaffingOptions(proposal_id=pid, ai=None, options=[], issue="stale")
    return s.StaffingOptions(
        proposal_id=pid,
        ai=payload.get("ai"),
        options=payload["options"],
        issue=payload.get("issue"),
        alternatives=alternatives,
    )


FixPreview = s.ConflictFixDraft | Literal["generating", "failed", "unavailable", "stale"] | None


@contextmanager
def fix_snapshot() -> Iterator[Connection]:
    """Read the conflict and the replacement's capacity at the same instant.

    On writes, open this snapshot after locking the reviewed request. Its version
    is then stable, but a different request could still release both people.

    Yields:
        A read-only connection for all checks on one replacement.
    """
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield conn


def fix_is_current(conn: Connection, request_id: int, payload: dict) -> bool:
    """Check that the original conflict and its proposed cover are still valid.

    Args:
        conn: Snapshot shared by the conflict and capacity checks.
        request_id: Request whose event version has already been checked.
        payload: Saved fix or an unfinished preview.

    Returns:
        Whether the fix still covers the first conflict on the reviewed request.
    """
    if not payload.get("conflict"):
        return False
    conflicts = flow.conflicts(conn, request_id)
    if not conflicts or conflicts[0].model_dump(mode="json") != payload["conflict"]:
        return False
    gap = conflicts[0]
    replacement = next(c for c in payload["changes"] if c["action"] == "add")
    return matching.can_replace(
        conn,
        payload["line_id"],
        replacement["person"]["person_id"],
        gap.start_date,
        gap.end_date,
        replacement["fte"],
    )


def latest_fix(conn: Connection, request_id: int, user_id: int) -> FixPreview:
    """Read the manager's saved fix without starting another search.

    Args:
        conn: Authorized workspace connection.
        request_id: Request with a proposed team.
        user_id: Manager reviewing the suggestion.

    Returns:
        A verified fix, its preparation state, or None after dismissal or a version change.
    """
    row = conn.execute(
        """SELECT proposal_id, payload, (payload->>'generating_until')::timestamptz > now()
           FROM proposals p WHERE request_id=%s AND user_id=%s AND kind='fix'
             AND status='pending'
             AND event_id=(SELECT max(event_id) FROM request_events WHERE request_id=p.request_id)
           ORDER BY proposal_id DESC LIMIT 1""",
        (request_id, user_id),
    ).fetchone()
    if not row:
        return None
    pid, payload, waiting = row
    if "generating_until" in payload:
        return "generating" if waiting else "failed"
    if payload.get("issue"):
        return payload["issue"]
    if not fix_is_current(conn, request_id, payload):
        return "stale"
    return s.ConflictFixDraft(proposal_id=pid, **{"ai": None, **payload})


def retry_fix(conn: Connection, request_id: int, user_id: int) -> s.ConflictFixDraft:
    """Serialize retries and reuse a valid result from another reviewer.

    Args:
        conn: Authorized workspace transaction.
        request_id: Request whose first conflict needs cover.
        user_id: Manager requesting a new review after failure or dismissal.

    Returns:
        A verified suggestion with a proposal id owned by this manager.

    Raises:
        HTTPException: If a search is pending or the conflict cannot be covered.
    """
    # Ask Mistral only when no checked fix is waiting, and before locking the request.
    with fix_snapshot() as peek:
        waiting = isinstance(latest_fix(peek, request_id, user_id), s.ConflictFixDraft)
    advice = None if waiting else _fix_advice(request_id, None)
    # A queued retry would repeat the search if the first manager found no cover.
    flow.lock_request(conn, request_id, wait=False)
    with fix_snapshot() as snapshot:
        current = latest_fix(snapshot, request_id, user_id)
        if isinstance(current, s.ConflictFixDraft):
            return current
        if current == "generating":
            raise HTTPException(409, "A replacement is already being prepared.")

        version = flow.version(snapshot, request_id)
        # Share the calculation, never the id a manager can approve or dismiss.
        other = snapshot.execute(
            """SELECT payload FROM proposals
               WHERE request_id=%s AND event_id=%s AND kind='fix' AND status='pending'
                 AND user_id<>%s AND payload ? 'conflict'
               ORDER BY proposal_id DESC LIMIT 1""",
            (request_id, version, user_id),
        ).fetchone()
        if other and fix_is_current(snapshot, request_id, other[0]):
            payload = other[0]
        else:
            payload = _search_fix(snapshot, requests_data.detail(snapshot, request_id), advice)
            if not fix_is_current(snapshot, request_id, payload):
                raise HTTPException(409, "Availability changed. Review the current conflict.")

    conn.execute(
        """UPDATE proposals SET status='rejected'
           WHERE request_id=%s AND user_id=%s AND kind='fix' AND status='pending'""",
        (request_id, user_id),
    )
    pid = flow.save(conn, request_id, user_id, "fix", payload, version)
    return s.ConflictFixDraft(proposal_id=pid, **{"ai": None, **payload})
