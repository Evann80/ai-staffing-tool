"""Offer one change to the need on a line nobody can staff, for the account lead to decide.

Two changes are computed. A lowered level keeps one person and accepts one level less
on a single mandatory skill. A split keeps every level and shares a full-time seat
between two half-time roles. The staffing manager sends one of them, the customer's
account lead accepts or declines it, and only then does the line change. Nobody is
reserved at any step: after an acceptance the manager still proposes and confirms a
team as usual.
"""

from collections import defaultdict
from itertools import combinations

from fastapi import HTTPException
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from app import access, flow, matching, requests_data
from app.ai.concessions import verified_quotes
from app.api import schemas as s

# A line can only be revisited while no team on the request is waiting for a review.
OPEN = {"ready_to_staff", "confirmed"}
MAX_VARIANTS = 3
NOT_OPEN = (
    "An alternative can be sent once no draft is under review on this request. "
    "Confirm or clear the drafts on the other needs first."
)
NOTHING_HELPS = (
    "Neither a lower level nor two half-time roles makes anyone available. "
    "Revisit the dates, the region or the skills with the account lead."
)


class Payload(BaseModel):
    """What both roles reviewed, stored with the proposal and checked again at the decision."""

    line_id: int
    line_label: str
    variant: s.ConcessionVariant
    note: str
    condition: str | None
    evidence: list[s.Evidence]
    created_line_id: int | None = None
    reason: str | None = None


def _change(variant: s.ConcessionVariant) -> str:
    """Word a concession for the activity feed.

    Args:
        variant: Lowered level or split.

    Returns:
        For example "lowering Cloud infrastructure from Expert to Advanced".
    """
    if variant.kind == "split":
        return "sharing the seat between two half-time roles"
    before, after = s.SKILL_LEVELS[variant.from_level], s.SKILL_LEVELS[variant.to_level]
    return f"lowering {variant.skill_name} from {before} to {after}"


def _skills(skills: list[s.LineSkill]) -> str:
    """List skills with their level names for the request history.

    Args:
        skills: Mandatory skills of a line or of one half-time role.

    Returns:
        For example "Agent design (Advanced), Cloud infrastructure (Advanced)".
    """
    return ", ".join(f"{skill.name} ({s.SKILL_LEVELS[skill.min_level]})" for skill in skills)


def _request_id(conn: Connection, line_id: int) -> int:
    """Find the request that owns a line.

    Args:
        conn: Open database connection.
        line_id: Line selected in the staffing workspace.

    Returns:
        The id of its request.

    Raises:
        HTTPException: 404 for an unknown line.
    """
    row = conn.execute(
        "SELECT request_id FROM request_lines WHERE line_id=%s", (line_id,)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    return row[0]


def _line(request: s.RequestDetail, line_id: int) -> s.RequestLine:
    """Pick one line of a loaded request.

    Args:
        request: Request that owns the line.
        line_id: Line to return.

    Returns:
        The line with its skills, assignments and latest concession.
    """
    return next(line for line in request.lines if line.line_id == line_id)


def blocker(conn: Connection, request: s.RequestDetail, line: s.RequestLine) -> str | None:
    """Say why no concession applies, keeping conforming teams in the normal flow.

    Args:
        conn: Connection used to search for people under the current requirements.
        request: Request that owns the line.
        line: Line the manager is trying to staff.

    Returns:
        A reason to show, or None when the line is complete, vacant, not yet changed
        by a concession and nobody can contribute as requested.

    Raises:
        HTTPException: 422 if the line has no customer working day.
    """
    if request.status not in OPEN:
        return NOT_OPEN
    if line.missing_fields:
        return "Complete the request line before offering a concession."
    if line.assignments:
        return "This line already has people assigned."
    if line.concession and line.concession.status == "accepted":
        return "An accepted concession has already changed this line."
    if matching.options(conn, line.line_id):
        return "People are available under the current requirements."
    return None


def undecided(
    line: s.RequestLine, variants: list[s.ConcessionVariant]
) -> list[s.ConcessionVariant]:
    """Leave out the variant the account lead just declined, so it is not offered again.

    Args:
        line: Line with its latest concession, if any.
        variants: Alternatives computed for that line.

    Returns:
        The alternatives the account lead has not refused.
    """
    declined = (
        line.concession.variant_id
        if line.concession and line.concession.status == "declined"
        else None
    )
    return [variant for variant in variants if variant.variant_id != declined]


def _lowered(conn: Connection, line: s.RequestLine) -> list[s.ConcessionVariant]:
    """Simulate each mandatory skill one level lower and keep those that unlock coverage.

    Only one skill moves at a time and it stays mandatory. A level of 1 cannot be
    lowered, because an unrecorded skill would then qualify. Each simulation runs the
    usual solver, so leave, holidays and bookings are deducted day by day.

    Args:
        conn: Connection used by the solver.
        line: Complete line nobody can staff as requested.

    Returns:
        Variants without a key, widest projected coverage first. Each carries the
        solver's first plan, the one that maximises daily coverage.
    """
    demand = line.staffing.demand_fte_days
    found = []
    for skill in line.skills:
        if not skill.required or skill.min_level < 2:
            continue
        plans = matching.options(conn, line.line_id, lowered_skill_id=skill.skill_id)
        if not plans:
            continue
        found.append(
            s.ConcessionVariant(
                key="",
                variant_id=f"level:{skill.skill_id}",
                kind="level",
                skill_id=skill.skill_id,
                skill_name=skill.name,
                from_level=skill.min_level,
                to_level=skill.min_level - 1,
                covered_fte_days=round(demand - plans[0].short_days, 3),
                demand_fte_days=demand,
                uncovered=plans[0].uncovered,
                assignments=plans[0].assignments,
            )
        )
    found.sort(key=lambda variant: (-variant.covered_fte_days, variant.skill_id))
    return found


def _shares(first: s.Candidate, second: s.Candidate) -> tuple[list[int], list[int], int] | None:
    """Give each mandatory skill to whichever of two people holds the higher level.

    Args:
        first: One person free at half time, with their levels on the line's skills.
        second: Another one. Both list the skills in the same order.

    Returns:
        The skill ids each person would own and the sum of the owners' levels, or
        None when neither meets a mandatory level or one of them would own nothing.
    """
    mine, theirs, strength = [], [], 0
    for one, other in zip(first.skill_matches, second.skill_matches, strict=True):
        if not one.required:
            continue
        level = one.level if one.level >= one.min_level else 0
        other_level = other.level if other.level >= other.min_level else 0
        if not level and not other_level:
            return None
        # At equal levels the skill goes to the role that owns fewer so far.
        if level > other_level or (level == other_level and len(mine) <= len(theirs)):
            mine.append(one.skill_id)
        else:
            theirs.append(one.skill_id)
        strength += max(level, other_level)
    if not mine or not theirs:
        return None
    return mine, theirs, strength


def _split(conn: Connection, line: s.RequestLine) -> s.ConcessionVariant | None:
    """Look for two half-time people who meet every mandatory level together.

    Only one full-time seat is shared. Both people must be free at half time on every
    customer working day, inside the line's region policy. Every mandatory skill keeps
    its level and gets one owner. Among the ways to share the skills, the one most
    pairs agree on is kept, because it depends least on a single person.

    Args:
        conn: Connection reading capacity and recorded levels.
        line: Complete line nobody can staff as requested.

    Returns:
        The split with its two roles and the strongest pair as projected team, or
        None when the seat cannot be shared.
    """
    required = {skill.skill_id: skill for skill in line.skills if skill.required}
    if line.headcount != 1 or line.fte != 1 or len(required) < 2:
        return None
    free = [
        person
        for person in matching.half_time(conn, line.line_id)
        if any(m.required and m.level >= m.min_level for m in person.skill_matches)
    ]
    pairs = defaultdict(list)
    for first, second in combinations(free, 2):
        shares = _shares(first, second)
        if not shares:
            continue
        mine, theirs, strength = shares
        # The same two roles must compare equal whoever comes first in the pair.
        if mine > theirs:
            mine, theirs, first, second = theirs, mine, second, first
        pairs[tuple(mine), tuple(theirs)].append((strength, first, second))
    if not pairs:
        return None

    roles, teams = min(pairs.items(), key=lambda item: (-len(item[1]), item[0]))
    _, *team = min(teams, key=lambda t: (-t[0], t[1].person.person_id, t[2].person.person_id))
    half = line.fte / 2
    parts = []
    for index, ids in enumerate(roles):
        skills = [required[skill_id] for skill_id in ids]
        parts.append(
            s.SplitPart(
                label=f"{line.label} · {' + '.join(skill.name for skill in skills)}",
                fte=half,
                skills=skills,
                people=len({found[index + 1].person.person_id for found in teams}),
            )
        )
    demand = line.staffing.demand_fte_days
    return s.ConcessionVariant(
        key="",
        variant_id="split:" + "|".join("+".join(map(str, ids)) for ids in roles),
        kind="split",
        parts=parts,
        covered_fte_days=demand,
        demand_fte_days=demand,
        uncovered=[],
        assignments=[
            s.ProposedAssignment(
                person_id=holder.person.person_id,
                full_name=holder.person.full_name,
                start_date=line.start_date,
                end_date=line.end_date,
                fte=half,
            )
            for holder in team
        ],
    )


def variants(conn: Connection, line: s.RequestLine) -> list[s.ConcessionVariant]:
    """Compute what a manager can offer on a line nobody can staff as requested.

    Args:
        conn: Connection used by the solver.
        line: Complete line nobody can staff as requested.

    Returns:
        At most three variants with keys A to C: lowered levels by projected
        coverage, then the split when the seat can be shared.
    """
    lowered = _lowered(conn, line)
    split = _split(conn, line)
    kept = [*lowered[: MAX_VARIANTS - 1], split] if split else lowered[:MAX_VARIANTS]
    for key, variant in zip("ABC", kept, strict=False):
        variant.key = key
    return kept


def find(conn: Connection, request: s.RequestDetail, line: s.RequestLine) -> s.Alternatives:
    """Compute the alternatives for a line, without saving or reserving anything.

    Args:
        conn: Connection authorized for the staffing workspace.
        request: Request that owns the line.
        line: Line selected by the manager.

    Returns:
        The variants, or the reason none is offered. No model is called here.

    Raises:
        HTTPException: 422 if the line has no customer working day.
    """
    reason = blocker(conn, request, line)
    found = [] if reason else variants(conn, line)
    if not reason and not found:
        reason = NOTHING_HELPS
    return s.Alternatives(blocker=reason, variants=found)


def send(
    conn: Connection, line_id: int, user_id: int, body: s.SendConcessionIn
) -> s.RequestStatusChange:
    """Record a concession for the account lead after recomputing it under the request lock.

    The event is written first and the proposal is tied to the version it creates.
    Sending therefore never makes the concession stale by itself. Any later event does.

    Args:
        conn: Transaction that will hold the request lock.
        line_id: Line nobody can staff as requested.
        user_id: Staffing manager sending the concession.
        body: Chosen variant, reviewed version, risk note, optional condition and quotes.

    Returns:
        The request id and its unchanged status.

    Raises:
        HTTPException: 404 for an unknown line, 409 if the request changed, the line no
            longer qualifies or the variant disappeared, 422 for an unverifiable quote.
    """
    request_id = _request_id(conn, line_id)
    status = flow.lock_request(conn, request_id)
    request = requests_data.detail(conn, request_id)
    if request.event_id != body.event_id:
        raise HTTPException(409, "Request changed. Refresh and review the alternatives again.")
    line = _line(request, line_id)
    reason = blocker(conn, request, line)
    if reason:
        raise HTTPException(409, reason)
    variant = next((v for v in variants(conn, line) if v.variant_id == body.variant_id), None)
    if variant is None:
        raise HTTPException(409, "This alternative is no longer available. Refresh the list.")

    team = {assignment.person_id for assignment in variant.assignments}
    bios = dict(
        conn.execute("SELECT person_id, bio FROM people WHERE person_id = ANY(%s)", (sorted(team),))
    )
    try:
        evidence = verified_quotes(body.evidence, team, bios)
    except ValueError:
        raise HTTPException(
            422, "Each quote must be copied from the profile of a person in the projected team."
        ) from None

    sent = Payload(
        line_id=line_id,
        line_label=line.label,
        variant=variant,
        note=body.note,
        condition=body.condition or None,
        evidence=evidence,
    )
    # Only the latest concession on a line can be decided.
    conn.execute(
        """UPDATE proposals SET status='rejected'
           WHERE request_id=%s AND kind='concession' AND status='pending'
             AND payload->>'line_id'=%s""",
        (request_id, str(line_id)),
    )
    text = sent.note
    if sent.condition:
        text += f"\nCustomer condition: {sent.condition}"
    summary = f"Proposed {_change(variant)} on {line.label}"
    flow.record(conn, request_id, user_id, "concession_proposed", summary, text=text)
    flow.save(
        conn,
        request_id,
        user_id,
        "concession",
        sent.model_dump(mode="json"),
        flow.version(conn, request_id),
    )
    return s.RequestStatusChange(request_id=request_id, status=status)


def _obstacle(
    conn: Connection, request: s.RequestDetail, line: s.RequestLine, sent: Payload
) -> str | None:
    """Explain why a sent concession can no longer be applied as it was reviewed.

    Leave and other requests change capacity without changing this request's version,
    so the projected team is recomputed and compared with the one both roles saw.

    Args:
        conn: Connection used to recompute the variants.
        request: Current request.
        line: Line targeted by the concession.
        sent: Concession stored when the manager sent it.

    Returns:
        A reason to show, or None if the same people still cover the same days.
    """
    reason = blocker(conn, request, line)
    if reason:
        return reason
    for variant in variants(conn, line):
        if (
            variant.variant_id == sent.variant.variant_id
            and variant.assignments == sent.variant.assignments
        ):
            return None
    return (
        "Availability changed since this concession was sent. "
        "Ask the staffing manager for an updated one."
    )


def _set_level(conn: Connection, sent: Payload, level: int) -> s.FieldChange:
    """Change the minimum level of the conceded skill. It stays mandatory.

    Args:
        conn: Transaction holding the request lock.
        sent: Concession naming the line and the skill.
        level: New minimum level.

    Returns:
        The change with the level names shown in the application.
    """
    variant = sent.variant
    before = variant.to_level if level == variant.from_level else variant.from_level
    conn.execute(
        "UPDATE line_skills SET min_level=%s WHERE line_id=%s AND skill_id=%s",
        (level, sent.line_id, variant.skill_id),
    )
    return s.FieldChange(
        line_id=sent.line_id,
        line_label=sent.line_label,
        field=f"{variant.skill_name} level",
        before=s.SKILL_LEVELS[before],
        after=s.SKILL_LEVELS[level],
    )


def _split_line(conn: Connection, proposal_id: int, sent: Payload) -> list[s.FieldChange]:
    """Turn the line into the first half-time role and add a line for the second one.

    Dates, region, remote policy and headcount are copied, so the daily volume of the
    request is unchanged. Optional skills stay on both roles.

    Args:
        conn: Transaction holding the request lock.
        proposal_id: Concession that remembers the created line, for a later merge.
        sent: Concession with the two roles reviewed by both sides.

    Returns:
        The changes for the request history.
    """
    kept, moved = sent.variant.parts
    moved_ids = [skill.skill_id for skill in moved.skills]
    created = conn.execute(
        """INSERT INTO request_lines
               (request_id, label, headcount, fte, start_date, end_date, region_code, remote_ok)
           SELECT request_id, %s, headcount, %s, start_date, end_date, region_code, remote_ok
           FROM request_lines WHERE line_id=%s
           RETURNING line_id""",
        (moved.label, moved.fte, sent.line_id),
    ).fetchone()[0]
    conn.execute(
        """INSERT INTO line_skills (line_id, skill_id, required, min_level)
           SELECT %s, skill_id, required, min_level FROM line_skills
           WHERE line_id=%s AND (NOT required OR skill_id = ANY(%s))""",
        (created, sent.line_id, moved_ids),
    )
    conn.execute(
        "DELETE FROM line_skills WHERE line_id=%s AND skill_id = ANY(%s)", (sent.line_id, moved_ids)
    )
    conn.execute(
        "UPDATE request_lines SET label=%s, fte=%s WHERE line_id=%s",
        (kept.label, kept.fte, sent.line_id),
    )
    conn.execute(
        "UPDATE proposals SET payload = payload || %s WHERE proposal_id=%s",
        (Jsonb({"created_line_id": created}), proposal_id),
    )
    line = {"line_id": sent.line_id, "line_label": sent.line_label}
    return [
        s.FieldChange(
            **line, field="fte", before=f"{kept.fte + moved.fte:g}", after=f"{kept.fte:g}"
        ),
        s.FieldChange(
            **line,
            field="skills",
            before=_skills(kept.skills + moved.skills),
            after=_skills(kept.skills),
        ),
        s.FieldChange(
            line_id=created,
            line_label=moved.label,
            field="half-time role added",
            before=None,
            after=_skills(moved.skills),
        ),
    ]


def accept(
    conn: Connection,
    request_id: int,
    user_id: int,
    proposal_id: int,
    payload: dict,
    condition_confirmed: bool,
) -> None:
    """Change the line once the account lead agrees. Reserve nobody.

    Args:
        conn: Transaction holding the request lock, after the version check.
        request_id: Request that owns the line.
        user_id: Account lead of the customer.
        proposal_id: Concession being accepted.
        payload: Concession stored when the manager sent it.
        condition_confirmed: Explicit confirmation of the customer condition, if any.

    Raises:
        HTTPException: 422 if a condition is not confirmed, 409 if the line no longer
            qualifies or the projected team changed.
    """
    sent = Payload.model_validate(payload)
    if sent.condition and not condition_confirmed:
        raise HTTPException(422, "Confirm the customer condition before accepting.")
    request = requests_data.detail(conn, request_id)
    reason = _obstacle(conn, request, _line(request, sent.line_id), sent)
    if reason:
        raise HTTPException(409, reason)
    if sent.variant.kind == "split":
        diff = _split_line(conn, proposal_id, sent)
    else:
        diff = [_set_level(conn, sent, sent.variant.to_level)]
    flow.record(
        conn,
        request_id,
        user_id,
        "concession_accepted",
        f"Accepted {_change(sent.variant)} on {sent.line_label}",
        text=f"Customer condition confirmed: {sent.condition}" if sent.condition else None,
        diff=diff,
    )


def decline(
    conn: Connection,
    request_id: int,
    user_id: int,
    proposal_id: int,
    payload: dict,
    reason: str | None,
) -> None:
    """Record the refusal and its reason for the staffing manager. The need stays as it was.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request that owns the line.
        user_id: Account lead of the customer.
        proposal_id: Pending concession being declined.
        payload: Concession stored when the manager sent it.
        reason: Why the customer cannot accept it, if the account lead said so.
    """
    sent = Payload.model_validate(payload)
    summary = f"Declined {_change(sent.variant)} on {sent.line_label}"
    flow.record(conn, request_id, user_id, "concession_declined", summary, reason or None)
    if reason:
        conn.execute(
            "UPDATE proposals SET payload = payload || %s WHERE proposal_id=%s",
            (Jsonb({"reason": reason}), proposal_id),
        )


def _merge_back(conn: Connection, request_id: int, sent: Payload) -> list[s.FieldChange]:
    """Undo a split: restore the full-time line and delete the second role.

    Args:
        conn: Transaction holding the request lock.
        request_id: Request that owns both lines.
        sent: Accepted split with the id of the line it created.

    Returns:
        The changes for the request history.

    Raises:
        HTTPException: 409 if the two roles no longer mirror each other or the second
            one keeps a booking history.
    """
    kept, moved = sent.variant.parts
    created = sent.created_line_id
    mirrored = conn.execute(
        """SELECT a.start_date = b.start_date AND a.end_date = b.end_date
                  AND a.fte = b.fte AND a.headcount = b.headcount
                  AND a.region_code = b.region_code AND a.remote_ok = b.remote_ok
           FROM request_lines a, request_lines b WHERE a.line_id=%s AND b.line_id=%s""",
        (sent.line_id, created),
    ).fetchone()
    if not mirrored or not mirrored[0]:
        raise HTTPException(409, "The two roles no longer match. Change the plan instead.")
    # Released bookings still reference the line, so it cannot be deleted.
    history = conn.execute(
        "SELECT 1 FROM assignments WHERE line_id=%s LIMIT 1", (created,)
    ).fetchone()
    if history:
        raise HTTPException(409, "The second role has a booking history. Change the plan instead.")
    conn.execute(
        """UPDATE proposals SET status='rejected'
           WHERE request_id=%s AND kind='concession' AND status='pending'
             AND payload->>'line_id'=%s""",
        (request_id, str(created)),
    )
    conn.execute("DELETE FROM line_skills WHERE line_id=%s", (created,))
    conn.execute("DELETE FROM request_lines WHERE line_id=%s", (created,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO line_skills (line_id, skill_id, required, min_level)
               VALUES (%s, %s, true, %s)
               ON CONFLICT (line_id, skill_id)
               DO UPDATE SET required = true, min_level = excluded.min_level""",
            [(sent.line_id, skill.skill_id, skill.min_level) for skill in moved.skills],
        )
    conn.execute(
        "UPDATE request_lines SET label=%s, fte=%s WHERE line_id=%s",
        (sent.line_label, kept.fte + moved.fte, sent.line_id),
    )
    line = {"line_id": sent.line_id, "line_label": sent.line_label}
    return [
        s.FieldChange(
            **line, field="fte", before=f"{kept.fte:g}", after=f"{kept.fte + moved.fte:g}"
        ),
        s.FieldChange(
            **line,
            field="skills",
            before=_skills(kept.skills),
            after=_skills(kept.skills + moved.skills),
        ),
    ]


def revert(conn: Connection, proposal_id: int, user_id: int) -> s.ProposalOutcome:
    """Restore the original need of an accepted concession while nobody is assigned.

    Args:
        conn: Transaction that locks the request before the proposal.
        proposal_id: Accepted concession.
        user_id: Account lead of the customer.

    Returns:
        The reverted outcome and the unchanged request status.

    Raises:
        HTTPException: 404 for an unknown concession or another lead's request, 403 for
            another role, 409 if it is not in force, a review is pending, people are
            already assigned or a split can no longer be merged.
    """
    row = conn.execute(
        "SELECT request_id FROM proposals WHERE proposal_id=%s AND kind='concession'",
        (proposal_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Proposal not found.")
    request_id = row[0]
    access.request_role(conn, user_id, request_id, "account_lead")
    status = flow.lock_request(conn, request_id)
    row = conn.execute(
        "SELECT payload FROM proposals WHERE proposal_id=%s AND status='applied' FOR UPDATE",
        (proposal_id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "This concession is not in force. Refresh this request.")
    if status not in OPEN:
        raise HTTPException(409, "Finish the current review before restoring the need.")
    sent = Payload.model_validate(row[0])
    lines = [sent.line_id, *([sent.created_line_id] if sent.created_line_id else [])]
    assigned = conn.execute(
        """SELECT 1 FROM assignments
           WHERE line_id = ANY(%s) AND status IN ('confirmed','proposed') LIMIT 1""",
        (lines,),
    ).fetchone()
    if assigned:
        raise HTTPException(
            409, "People are already assigned under this concession. Ask the staffing manager."
        )
    if sent.variant.kind == "split":
        diff = _merge_back(conn, request_id, sent)
        summary = f"Merged the two half-time roles back into {sent.line_label}"
    else:
        diff = [_set_level(conn, sent, sent.variant.from_level)]
        before = s.SKILL_LEVELS[sent.variant.from_level]
        summary = f"Restored {sent.variant.skill_name} to {before} on {sent.line_label}"
    conn.execute("UPDATE proposals SET status='reverted' WHERE proposal_id=%s", (proposal_id,))
    flow.record(conn, request_id, user_id, "concession_reverted", summary, diff=diff)
    return s.ProposalOutcome(
        proposal_id=proposal_id, outcome="reverted", request_id=request_id, status=status
    )


def check_availability(conn: Connection, request: s.RequestDetail) -> None:
    """Tell both roles whether the people behind a concession are still available.

    Runs when one request is opened. A pending concession is available when the
    projected team is unchanged. An accepted one is available while a team exists for
    the changed need, on both roles for a split. Lines with people assigned keep
    `team_available` at null.

    Args:
        conn: Connection reading current capacity.
        request: Request about to be returned, updated in place.
    """
    if request.status == "cancelled":
        return
    for line in request.lines:
        concession = line.concession
        if not concession or line.assignments or line.missing_fields:
            continue
        if concession.status not in {"pending", "accepted"}:
            continue
        payload = conn.execute(
            "SELECT payload FROM proposals WHERE proposal_id=%s", (concession.proposal_id,)
        ).fetchone()[0]
        sent = Payload.model_validate(payload)
        try:
            if concession.status == "pending":
                concession.team_available = _obstacle(conn, request, line, sent) is None
            else:
                lines = [line.line_id, *([sent.created_line_id] if sent.created_line_id else [])]
                concession.team_available = all(matching.options(conn, lid) for lid in lines)
        except HTTPException:
            # A later plan change can leave the line without any customer working day.
            concession.team_available = False
