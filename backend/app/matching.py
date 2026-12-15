"""Rank candidates and simulate replacing all assignments on one request line."""

from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from psycopg import Connection, Cursor
from psycopg.rows import DictRow, dict_row

from app import flow, requests_data
from app.api.schemas import (
    SKILL_LEVELS,
    AvailabilitySegment,
    Candidate,
    CandidateList,
    ManualAssignmentIn,
    ManualMemberPreview,
    ManualPreviewOut,
    ManualWarning,
    PersonFit,
    PersonSummary,
    ProposedAssignment,
    SkillMatch,
    StaffingOption,
)
from app.request_coverage import Workdays, outdated_lines, uncovered_periods


@dataclass
class _Line:
    """The demand and customer working days for the period under review."""

    start: date
    end: date
    region: str
    remote_ok: bool
    headcount: int
    fte: Decimal
    days: list[date]


@dataclass
class _Match:
    """Keep exact, allocatable FTE per working day alongside the display values."""

    candidate: Candidate
    capacity: dict[date, Decimal]
    expertise: int


@dataclass
class NearMiss:
    """A person kept off a line by one constraint only.

    Attributes:
        candidate: The person, with levels and availability over the line's period.
        reason: "partial_availability" when every mandatory level is met but some
            working days are not free, "one_level_below" when every day is free but
            one mandatory skill is recorded one level under the requirement.
        skill: The skill one level short, in the second case.
        blocked: In the first case, the stretches with too little free FTE on at least
            one customer working day.
    """

    candidate: Candidate
    reason: Literal["partial_availability", "one_level_below"]
    skill: SkillMatch | None = None
    blocked: list[AvailabilitySegment] = field(default_factory=list)


def candidates(
    conn: Connection,
    line_id: int,
    include_remote: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> CandidateList:
    """Rank qualified people who can contribute on at least one customer working day.

    Args:
        conn: Open database connection. The caller owns the transaction.
        line_id: Line to replace, including any assignments already on it.
        include_remote: Preview other regions even for an on-site line.
        start: First day to inspect, defaulting to the start of the line.
        end: Last day to inspect, defaulting to the end of the line.

    Returns:
        Ranked candidates and the count excluded by the region filter.

    Raises:
        HTTPException: 404 for an unknown line or 422 for invalid demand or dates.
    """
    line, pool, hidden = _load(conn, line_id, include_remote, start, end)
    visible = [match.candidate for match in pool.values()]
    visible.sort(key=lambda c: (-c.score, -c.free_days, c.person.person_id))
    return CandidateList(
        line_id=line_id,
        start_date=line.start,
        end_date=line.end,
        working_days=len(line.days),
        hidden_out_of_region=hidden,
        candidates=visible,
    )


def _demand(
    cur: Cursor[DictRow], line_id: int, start: date | None, end: date | None, shift_days: int = 0
) -> tuple[int, _Line, list[DictRow]]:
    """Validate the line and distinguish customer working days from the full calendar.

    Args:
        cur: Cursor returning named columns.
        line_id: Line to replace.
        start: Optional first day within the line.
        end: Optional last day within the line.
        shift_days: Simulate the whole line moved by this many days.

    Returns:
        Request id, demand and calendar days with holidays and leave.

    Raises:
        HTTPException: 404 for a missing line or 422 for incomplete or invalid demand.
    """
    row = cur.execute(
        """
        SELECT l.*, r.status, c.country_code,
               EXISTS(SELECT FROM line_skills s WHERE s.line_id = l.line_id) AS has_skills
        FROM request_lines l
        JOIN staffing_requests r USING (request_id)
        JOIN customers c USING (customer_id)
        WHERE l.line_id = %s
        """,
        [line_id],
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Request line not found.")
    if row["status"] == "cancelled":
        raise HTTPException(422, "This request has been cancelled.")
    required = ("start_date", "end_date", "region_code", "headcount", "fte")
    if not row["has_skills"] or any(row[field] is None for field in required):
        raise HTTPException(422, "Complete the request line before matching people.")
    if shift_days:
        # A what-if reads the line as if it had moved. The stored dates stay as they are.
        row["start_date"] += timedelta(days=shift_days)
        row["end_date"] += timedelta(days=shift_days)
    start = start or row["start_date"]
    end = end or row["end_date"]
    if not row["start_date"] <= start <= end <= row["end_date"]:
        raise HTTPException(422, "Choose an ordered date range within the request line.")

    calendar = cur.execute(
        """
        SELECT d.day, d.is_weekday,
               ARRAY(SELECT country_code FROM holidays WHERE day = d.day) AS holidays,
               ARRAY(SELECT person_id FROM time_off
                     WHERE d.day BETWEEN start_date AND end_date) AS on_leave
        FROM calendar d
        WHERE d.day BETWEEN %s AND %s
        ORDER BY d.day
        """,
        [start, end],
    ).fetchall()
    if len(calendar) != (end - start).days + 1:
        raise HTTPException(422, "The dates fall outside the staffing calendar.")
    days = [
        d["day"] for d in calendar if d["is_weekday"] and row["country_code"] not in d["holidays"]
    ]
    if not days:
        raise HTTPException(422, "There are no customer working days in this period.")
    line = _Line(
        start, end, row["region_code"], row["remote_ok"], row["headcount"], row["fte"], days
    )

    return row["request_id"], line, calendar


def _load(
    conn: Connection,
    line_id: int,
    include_remote: bool,
    start: date | None = None,
    end: date | None = None,
    person_id: int | None = None,
    person_ids: Collection[int] | None = None,
    lowered_skill_id: int | None = None,
    any_level: bool = False,
    shift_days: int = 0,
) -> tuple[_Line, dict[int, _Match], int]:
    """Load the ranked pool or inspect named profiles regardless of eligibility.

    Args:
        conn: Open database connection.
        line_id: Line whose existing bookings are being replaced.
        include_remote: Allow other regions regardless of the stored preference.
        start: Optional first day within the line.
        end: Optional last day within the line.
        person_id: Inspect one person even if excluded from the ranking.
        person_ids: Inspect a group of people even if excluded from the ranking.
        lowered_skill_id: Simulate this skill one level lower without editing the line.
        any_level: Keep people below a mandatory level, to look for two people who
            meet the levels together.
        shift_days: Simulate the whole line moved by this many days.

    Returns:
        Demand, matching results by id and the number hidden by region.

    Raises:
        HTTPException: 404 for a missing line or 422 for invalid demand or dates.
    """
    ids = (
        [person_id]
        if person_id is not None
        else (list(person_ids) if person_ids is not None else None)
    )
    with conn.cursor(row_factory=dict_row) as cur:
        request_id, line, calendar = _demand(cur, line_id, start, end, shift_days)
        # A proposal replaces the whole sibling line, even on dates or for
        # people it no longer covers. Other requests still reserve confirmed FTE.
        bookings = cur.execute(
            """
            WITH staged AS (
                SELECT DISTINCT line_id
                FROM assignments JOIN request_lines USING (line_id)
                WHERE request_id = %s AND status = 'proposed'
            )
            SELECT a.person_id, d.day, sum(a.fte) AS booked
            FROM assignments a
            JOIN request_lines l USING (line_id)
            JOIN staffing_requests r USING (request_id)
            JOIN calendar d ON d.day BETWEEN a.start_date AND a.end_date
            LEFT JOIN staged s ON s.line_id = a.line_id
            WHERE d.day BETWEEN %s AND %s AND a.line_id <> %s AND r.status <> 'cancelled'
              AND a.status = CASE WHEN s.line_id IS NULL THEN 'confirmed' ELSE 'proposed' END
            GROUP BY a.person_id, d.day
            """,
            [request_id, line.start, line.end, line_id],
        )
        load = {(b["person_id"], b["day"]): b["booked"] for b in bookings}

        # A lowered level never drops below 1, so an unrecorded skill (level 0)
        # cannot satisfy a mandatory requirement.
        profiles = cur.execute(
            """
            SELECT p.person_id, p.full_name, p.city, p.job_title, p.seniority,
                   p.country_code, c.region_code, p.capacity_fte,
                   json_agg(json_build_object(
                       'skill_id', s.skill_id, 'name', s.name, 'level', coalesce(ps.level, 0),
                       'required', ls.required, 'min_level', ls.min_level
                   ) ORDER BY ls.required DESC, s.skill_id) AS skills
            FROM people p
            JOIN countries c USING (country_code)
            JOIN (
                SELECT skill_id, required,
                       CASE WHEN skill_id = %s::int THEN greatest(min_level - 1, 1)
                            ELSE min_level END AS min_level
                FROM line_skills WHERE line_id = %s
            ) ls ON true
            JOIN skills s USING (skill_id)
            LEFT JOIN person_skills ps ON ps.person_id = p.person_id AND ps.skill_id = ls.skill_id
            WHERE (%s::int[] IS NULL OR p.person_id = ANY(%s))
            GROUP BY p.person_id, c.region_code
            HAVING %s::int[] IS NOT NULL OR %s
                OR bool_and(NOT ls.required OR coalesce(ps.level, 0) >= ls.min_level)
            ORDER BY p.person_id
            """,
            [lowered_skill_id, line_id, ids, ids, ids, any_level],
        )
        pool = {}
        hidden = 0
        for profile in profiles:
            match = _match(line, profile, calendar, load)
            if ids is not None:
                pool[profile["person_id"]] = match
            elif not match.capacity:
                continue
            elif include_remote or line.remote_ok or profile["region_code"] == line.region:
                pool[profile["person_id"]] = match
            else:
                hidden += 1
    return line, pool, hidden


def _match(
    line: _Line, profile: DictRow, calendar: list[DictRow], load: dict[tuple[int, date], Decimal]
) -> _Match:
    """Build the whole calendar bar but only allocate on customer working days.

    Args:
        line: Demand within the selected period.
        profile: Person and recorded levels for the requested skills.
        calendar: Ordered calendar days with national holidays and leave.
        load: Reserved FTE by person and day.

    Returns:
        The public candidate, daily capacity capped at one seat and skill score.
    """
    person = PersonSummary.model_validate(profile)
    skills = [SkillMatch.model_validate(s) for s in profile["skills"]]
    available = {}
    segments: list[AvailabilitySegment] = []
    for entry in calendar:
        day = entry["day"]
        booked = load.get((person.person_id, day), Decimal(0))
        free = max(Decimal(0), profile["capacity_fte"] - booked)
        if person.country_code in entry["holidays"]:
            kind, free = "holiday", Decimal(0)
        elif person.person_id in entry["on_leave"]:
            kind, free = "leave", Decimal(0)
        elif not free:
            kind = "booked"
        else:
            kind = "partly_booked" if booked else "free"
            available[day] = free

        if segments and segments[-1].kind == kind and segments[-1].free_fte == float(free):
            segments[-1].end_date = day
        else:
            segments.append(
                AvailabilitySegment(start_date=day, end_date=day, kind=kind, free_fte=float(free))
            )

    working = [available[d] for d in line.days if d in available]
    capacity = {d: min(line.fte, available[d]) for d in line.days if d in available}
    # 50 points for levels (mandatory skills carry twice the weight), 40 for
    # the share of one seat covered and 10 for being based in the requested region.
    points = sum(s.level * (2 if s.required else 1) for s in skills if s.level >= s.min_level)
    maximum = sum(3 * (2 if s.required else 1) for s in skills)
    expertise = round(50 * points / maximum)
    share = sum(capacity.values()) / (len(line.days) * line.fte)
    score = expertise + round(40 * share) + 10 * (person.region_code == line.region)
    candidate = Candidate(
        person=person,
        score=score,
        skill_matches=skills,
        free_days=sum(free >= line.fte for free in working),
        partial_days=sum(free < line.fte for free in working),
        total_days=len(line.days),
        free_fte=float(min(working, default=0)),
        availability=segments,
    )
    return _Match(candidate, capacity, expertise)


def person_fit(conn: Connection, line_id: int, person_id: int, include_remote: bool) -> PersonFit:
    """Check one person against the full line without saving a draft.

    Args:
        conn: Open database connection.
        line_id: Line with the dates and skills to check.
        person_id: Person selected by name, including outside the ranked list.
        include_remote: Allow the manager to explicitly relax the region requirement.

    Returns:
        Availability, reasons preventing a proposal and the eligible assignment, if any.

    Raises:
        HTTPException: 404 for an unknown line or person, 422 for invalid demand.
    """
    row = conn.execute(
        """SELECT request_id, r.status
           FROM request_lines l JOIN staffing_requests r USING (request_id)
           WHERE l.line_id=%s""",
        (line_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    request_id, status = row
    version = flow.version(conn, request_id)
    line, pool, _ = _load(conn, line_id, include_remote, person_id=person_id)
    if person_id not in pool:
        raise HTTPException(404, "Person not found.")
    candidate = pool[person_id].candidate
    person = candidate.person
    outside = not line.remote_ok and person.region_code != line.region
    blockers = []
    for skill in candidate.skill_matches:
        if skill.required and skill.level < skill.min_level:
            blockers.append(f"Below the required level for {skill.name}.")
    if outside and not include_remote:
        blockers.append("Outside the requested region. Include remote candidates to consider them.")
    if candidate.free_days < candidate.total_days:
        blockers.append(f"Cannot cover {line.fte.normalize():f} FTE on every working day.")
    if status not in {"ready_to_staff", "proposed", "confirmed"}:
        blockers.append("Wait for the outstanding request details before proposing.")
    if line.headcount != 1:
        blockers.append("Use team options to staff multiple seats together.")

    # A new proposal supersedes the pending schedule first. Confirmed work stays booked.
    bookings = requests_data.assignments_by_line(conn, [request_id]).get(line_id, [])
    proposed = [a for a in bookings if a.status == "proposed"]
    current = proposed or bookings
    # A booking that no longer fits a revised need can be proposed again on the new dates.
    outdated = not proposed and line_id in outdated_lines(conn, [request_id])
    if len(current) == 1 and not outdated:
        booking = current[0]
        if (
            booking.person.person_id == person_id
            and booking.start_date <= line.days[0]
            and booking.end_date >= line.days[-1]
            and booking.fte == float(line.fte)
        ):
            blockers.append(f"{person.full_name} is already {booking.status} for the full period.")

    assignment = None
    if not blockers:
        assignment = ProposedAssignment(
            person_id=person_id,
            full_name=person.full_name,
            start_date=line.days[0],
            end_date=line.days[-1],
            fte=float(line.fte),
        )
    return PersonFit(
        event_id=version,
        candidate=candidate,
        blockers=blockers,
        assignment=assignment,
        replaces=list(dict.fromkeys(a.person.full_name for a in current)) if assignment else [],
        enable_remote=outside and include_remote,
    )


def can_replace(
    conn: Connection, line_id: int, person_id: int, start: date, end: date, fte: float
) -> bool:
    """Recheck only the saved replacement, without searching the candidate pool again.

    Args:
        conn: Connection reading current capacity, skills and leave.
        line_id: Line under review.
        person_id: Person suggested for this conflict.
        start: First day of the gap.
        end: Last day of the gap.
        fte: Allocation needed on each working day.

    Returns:
        Whether the person still meets the line constraints and covers the entire gap.
    """
    line, pool, _ = _load(conn, line_id, False, start, end, person_id=person_id)
    match = pool.get(person_id)
    if not match:
        return False
    # A named lookup also returns people outside the region or below the required level.
    if not line.remote_ok and match.candidate.person.region_code != line.region:
        return False
    if any(s.required and s.level < s.min_level for s in match.candidate.skill_matches):
        return False
    required = Decimal(str(fte))
    return all(match.capacity.get(day, 0) >= required for day in line.days)


def replacements(
    conn: Connection,
    line_id: int,
    start: date,
    end: date,
    fte: float,
    include_remote: bool = False,
) -> list[Candidate]:
    """Return qualified people covering the whole gap on customer working days.

    Args:
        conn: Open database connection.
        line_id: Line to repair.
        start: First day of the conflict.
        end: Last day of the conflict.
        fte: Allocation of the affected booking, possibly less than a full seat.
        include_remote: Also allow people outside the requested region.

    Returns:
        Candidates with enough capacity on each required day.

    Raises:
        HTTPException: 404 for a missing line or 422 for invalid demand or gap dates.
    """
    line, pool, _ = _load(conn, line_id, include_remote, start, end)
    required = Decimal(str(fte))
    return [
        match.candidate
        for match in pool.values()
        if all(match.capacity.get(day, 0) >= required for day in line.days)
    ]


def half_time(conn: Connection, line_id: int) -> list[Candidate]:
    """List people free for half of the seat on every customer working day.

    Levels are not filtered here: the caller looks for two people who meet the
    mandatory levels together. Region, leave, holidays and bookings apply as usual.

    Args:
        conn: Open database connection.
        line_id: Line whose seat could be shared by two people.

    Returns:
        Candidates within the line's region policy, in person id order, each with
        their recorded level on every skill of the line.

    Raises:
        HTTPException: 404 for an unknown line or 422 for invalid demand or dates.
    """
    line, pool, _ = _load(conn, line_id, False, any_level=True)
    half = line.fte / 2
    return [
        match.candidate
        for match in pool.values()
        if all(match.capacity.get(day, 0) >= half for day in line.days)
    ]


def near_misses(
    conn: Connection, line_id: int, include_remote: bool = False, limit: int = 5
) -> list[NearMiss]:
    """List the people a single constraint keeps off the line.

    Two cases count. Someone who meets every mandatory level and is free on some
    working days but not all: a person with no free day at the requested FTE is not
    near. Or someone free on every working day whose only shortfall is one mandatory
    skill, recorded exactly one level under the requirement. An unrecorded skill never
    counts, as for a lowered level.

    Args:
        conn: Open database connection.
        line_id: Line to inspect over its full period.
        include_remote: Also look in other regions for an on-site line.
        limit: Largest number of people to return.

    Returns:
        Near misses by decreasing matching score, then by person id.

    Raises:
        HTTPException: 404 for an unknown line or 422 for invalid demand or dates.
    """
    line, pool, _ = _load(conn, line_id, include_remote, any_level=True)
    found = []
    for match in pool.values():
        candidate = match.candidate
        short = [m for m in candidate.skill_matches if m.required and m.level < m.min_level]
        every_day = candidate.free_days == candidate.total_days
        one_below = (
            len(short) == 1 and short[0].level >= 1 and short[0].level == short[0].min_level - 1
        )
        if not short and 0 < candidate.free_days < candidate.total_days:
            blocked = [
                segment
                for segment in candidate.availability
                # Both sides as floats: 0.3 < Decimal("0.3") is true in Python.
                if segment.free_fte < float(line.fte)
                and any(segment.start_date <= day <= segment.end_date for day in line.days)
            ]
            found.append(NearMiss(candidate, "partial_availability", blocked=blocked))
        elif every_day and one_below:
            found.append(NearMiss(candidate, "one_level_below", short[0]))
    found.sort(key=lambda miss: (-miss.candidate.score, miss.candidate.person.person_id))
    return found[:limit]


def options(
    conn: Connection,
    line_id: int,
    include_remote: bool = False,
    lowered_skill_id: int | None = None,
    shift_days: int = 0,
) -> list[StaffingOption]:
    """Build up to three distinct, feasible replacements for the entire line.

    Args:
        conn: Open database connection. The caller owns the transaction.
        line_id: Line to staff using its stored dates and remote policy.
        include_remote: Also allow other regions when explicitly enabled by the manager.
        lowered_skill_id: Simulate this skill one level lower. Leave and bookings
            still apply day by day, and the line itself is not changed.
        shift_days: Simulate the line moved by this many days, earlier when negative.
            Holidays, leave and bookings are read for the moved period.

    Returns:
        Options in stable order, or an empty list if no person can contribute.

    Raises:
        HTTPException: 404 for an unknown line or 422 for invalid demand or dates.
    """
    line, pool, _ = _load(
        conn, line_id, include_remote, lowered_skill_id=lowered_skill_id, shift_days=shift_days
    )
    if not pool:
        return []

    first = _plan(line, pool)
    assignments = first[0]
    opening_team = {a.person_id for a in assignments if a.start_date == assignments[0].start_date}
    demand = line.headcount * line.fte * len(line.days)
    plans: list[StaffingOption] = []
    for title, rationale, plan in (
        (
            "Coverage and continuity",
            "Keep people in place while they offer the same coverage.",
            first,
        ),
        (
            "Specialist first",
            "Reserve one seat for the strongest available specialist, even part time.",
            _plan(line, pool, specialist=True),
        ),
        (
            "Alternative team",
            "Give other qualified people priority at equal daily coverage.",
            _plan(line, pool, avoid=opening_team),
        ),
    ):
        assignments, booked, handover = plan
        if any(p.assignments == assignments for p in plans):
            continue
        covered = sum(fte for _, fte in booked)
        short = demand - covered
        percent = round(100 * covered / demand)
        plans.append(
            StaffingOption(
                key="ABC"[len(plans)],
                title=title,
                rationale=rationale,
                handover=handover,
                coverage_pct=min(99, percent) if short else 100,
                short_days=float(short),
                uncovered=uncovered_periods(line.headcount * line.fte, booked),
                assignments=assignments,
            )
        )
    return plans


def _plan(
    line: _Line,
    pool: dict[int, _Match],
    *,
    specialist: bool = False,
    avoid: Collection[int] = (),
    priority: dict[int, int] | None = None,
) -> tuple[list[ProposedAssignment], Workdays, str]:
    """Fill at most one seat per person each day and merge unchanged allocations.

    Args:
        line: Complete demand with its customer working days.
        pool: People by id eligible for this scheduling pass.
        specialist: Give one seat to the highest skill score before filling the rest.
        avoid: Prefer alternatives to these people when daily FTE is equal.
        priority: Optional manager pick order used as tie-breaker instead of score.

    Returns:
        Inclusive assignment ranges, daily booked FTE and a summary of any handover.
    """
    assignments = []
    previous: dict[int, ProposedAssignment] = {}
    booked: Workdays = []
    handovers = 0
    handover = ""
    for day in line.days:
        # Without a minimum assignment length, the largest available rates each
        # day maximise total FTE-days. Keep incumbents when the rates tie.
        rates = {pid: m.capacity[day] for pid, m in pool.items() if day in m.capacity}
        ranked = sorted(
            rates,
            key=lambda pid: (
                -rates[pid],
                pid in avoid,
                pid not in previous,
                priority[pid] if priority is not None else -pool[pid].candidate.score,
                pid,
            ),
        )
        if specialist and ranked:
            lead = max(ranked, key=lambda pid: pool[pid].expertise)
            ranked.remove(lead)
            ranked.insert(0, lead)

        current = {}
        selected = ranked[: line.headcount]
        booked.append((day, sum((rates[pid] for pid in selected), Decimal(0))))
        for pid in selected:
            fte = float(rates[pid])
            if pid in previous and previous[pid].fte == fte:
                assignment = previous[pid]
                assignment.end_date = day
            else:
                assignment = ProposedAssignment(
                    person_id=pid,
                    full_name=pool[pid].candidate.person.full_name,
                    start_date=day,
                    end_date=day,
                    fte=fte,
                )
                assignments.append(assignment)
            current[pid] = assignment
        leaving = previous.keys() - current.keys()
        joining = current.keys() - previous.keys()
        handovers += min(len(leaving), len(joining))
        # Describe a specific handover only when the two people are unambiguous.
        if len(leaving) == len(joining) == 1:
            outgoing = previous[leaving.pop()]
            incoming = current[joining.pop()]
            handover = (
                f"{outgoing.full_name} covers {outgoing.fte:g} FTE "
                f"through {outgoing.end_date:%d %b}. "
                f"{incoming.full_name} takes over at {incoming.fte:g} FTE on {day:%d %b}."
            )
        previous = current

    assignments.sort(key=lambda a: (a.start_date, a.person_id))
    if handovers > 1:
        handover = f"The team changes hands {handovers} times during this period."
    return assignments, booked, handover


def _member_warnings(
    line: _Line,
    match: _Match,
    member_slots: list[ProposedAssignment],
    member_fte_days: Decimal,
    seat_demand: Decimal,
) -> tuple[list[ManualWarning], bool]:
    """Build the warnings for one person in a manual team preview.

    Args:
        line: Complete line demand and region policy.
        match: Candidate details, skills and daily free capacity.
        member_slots: Computed assignment slots for this person.
        member_fte_days: Total FTE-days scheduled for this person.
        seat_demand: FTE-days needed to fill one full seat across the line.

    Returns:
        Member warnings and whether an assigned member has a required skill gap.
    """
    candidate = match.candidate
    person = candidate.person
    assigned = bool(member_slots)
    warnings: list[ManualWarning] = []
    has_skill_gap = False
    for skill in candidate.skill_matches:
        if skill.required and skill.level < skill.min_level:
            actual = SKILL_LEVELS.get(skill.level, "None")
            needed = SKILL_LEVELS[skill.min_level]
            warnings.append(
                ManualWarning(kind="skill_gap", message=f"{skill.name}: {actual} ({needed} req.)")
            )
            if assigned:
                has_skill_gap = True
    outside = not line.remote_ok and person.region_code != line.region
    if outside:
        msg = f"Outside {line.region} (based in {person.region_code})."
        if assigned:
            msg += " Staging enables remote work."
        warnings.append(ManualWarning(kind="remote", message=msg))
    if not match.capacity:
        warnings.append(
            ManualWarning(
                kind="no_capacity", message="No free capacity on this line's working days."
            )
        )
    elif not assigned:
        warnings.append(
            ManualWarning(
                kind="redundant",
                message=(
                    "All seats are already covered on their free days by other selected people."
                ),
            )
        )
    elif member_fte_days < seat_demand:
        warnings.append(
            ManualWarning(
                kind="partial",
                message=(
                    f"Scheduled for {round(float(member_fte_days), 3):g} of "
                    f"{round(float(seat_demand), 3):g} seat FTE-days."
                ),
            )
        )
    return warnings, has_skill_gap


def _team_warnings(
    has_skill_gap: bool, enables_remote: bool, has_assignments: bool, short: Decimal
) -> list[ManualWarning]:
    """Summarize team-level warnings for a manual team preview.

    Args:
        has_skill_gap: Whether any assigned member is below a mandatory skill level.
        enables_remote: Whether staging enables remote work on an on-site line.
        has_assignments: Whether at least one slot was computed.
        short: Uncovered FTE-days remaining on the line.

    Returns:
        Team-level warnings. Only a skill gap prevents staging.
    """
    warnings: list[ManualWarning] = []
    if has_skill_gap:
        warnings.append(
            ManualWarning(
                kind="skill_gap",
                message=(
                    "Remove anyone below a required skill level, "
                    "or ask the account lead to lower it."
                ),
            )
        )
    if enables_remote:
        warnings.append(
            ManualWarning(kind="remote", message="Staging enables remote work for this need.")
        )
    if not has_assignments:
        warnings.append(
            ManualWarning(
                kind="no_capacity",
                message="Selected people have no free capacity on this line's working days.",
            )
        )
    elif short > 0:
        warnings.append(
            ManualWarning(
                kind="partial",
                message=f"Partial coverage: {round(float(short), 3):g} FTE-days remain open.",
            )
        )
    return warnings


def manual_preview(conn: Connection, line_id: int, person_ids: list[int]) -> ManualPreviewOut:
    """Compute conflict-free slots, coverage and warnings for manually chosen people.

    Unlike automated options, this shows people with required skill gaps or outside
    the requested region. A team with a skill gap can be previewed but not staged: only
    the account lead can lower a requirement. Daily capacity, leave and public holidays
    are always enforced.

    Args:
        conn: Open database connection.
        line_id: Complete line to preview on.
        person_ids: Ordered people added to the manual team builder.

    Returns:
        Computed assignments, per-person breakdown, coverage metrics and warnings.

    Raises:
        HTTPException: 404 for an unknown line or person, 422 for invalid demand or ids.
    """
    ordered_ids = list(dict.fromkeys(person_ids))
    if not ordered_ids or any(pid <= 0 for pid in ordered_ids):
        raise HTTPException(422, "Select at least one valid person.")
    row = conn.execute(
        """SELECT request_id, r.status
           FROM request_lines l JOIN staffing_requests r USING (request_id)
           WHERE l.line_id=%s""",
        (line_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Request line not found.")
    request_id, status = row
    version = flow.version(conn, request_id)
    line, pool, _ = _load(conn, line_id, include_remote=True, person_ids=ordered_ids)
    if any(pid not in pool for pid in ordered_ids):
        raise HTTPException(404, "Person not found.")

    priority = {pid: idx for idx, pid in enumerate(ordered_ids)}
    assignments, booked, _ = _plan(line, pool, priority=priority)
    seat_demand = line.fte * len(line.days)
    members: list[ManualMemberPreview] = []
    has_skill_gap = False

    for pid in ordered_ids:
        match = pool[pid]
        member_slots = [a for a in assignments if a.person_id == pid]
        member_fte_days = sum(
            (
                Decimal(str(slot.fte))
                for day in line.days
                for slot in member_slots
                if slot.start_date <= day <= slot.end_date
            ),
            Decimal(0),
        )
        warnings, member_gap = _member_warnings(
            line, match, member_slots, member_fte_days, seat_demand
        )
        has_skill_gap = has_skill_gap or member_gap
        members.append(
            ManualMemberPreview(
                person=match.candidate.person,
                skill_matches=match.candidate.skill_matches,
                assignments=member_slots,
                covered_fte_days=round(float(member_fte_days), 3),
                warnings=warnings,
            )
        )

    bookings = requests_data.assignments_by_line(conn, [request_id]).get(line_id, [])
    proposed = [a for a in bookings if a.status == "proposed"]
    current = proposed or bookings
    replaces = list(dict.fromkeys(a.person.full_name for a in current)) if assignments else []

    demand = line.headcount * line.fte * len(line.days)
    covered = sum((fte for _, fte in booked), Decimal(0))
    short = demand - covered
    percent = round(100 * covered / demand) if demand else 0
    assigned_ids = {a.person_id for a in assignments}
    enables_remote = any(
        not line.remote_ok and pool[pid].candidate.person.region_code != line.region
        for pid in assigned_ids
    )
    return ManualPreviewOut(
        line_id=line_id,
        event_id=version,
        members=members,
        assignments=assignments,
        coverage_pct=min(99, percent) if short else 100,
        covered_fte_days=round(float(covered), 3),
        demand_fte_days=round(float(demand), 3),
        short_days=round(float(short), 3),
        uncovered=uncovered_periods(line.headcount * line.fte, booked),
        replaces=replaces,
        enables_remote=enables_remote,
        warnings=_team_warnings(has_skill_gap, enables_remote, bool(assignments), short),
        can_stage=bool(assignments)
        and not has_skill_gap
        and status in {"ready_to_staff", "proposed", "confirmed"},
    )


def _unavailability_cause(segments: list[AvailabilitySegment], day: date) -> str:
    """Return a readable cause for a day where a person lacks enough free FTE.

    Args:
        segments: Daily availability bar computed for the person.
        day: Customer working day that failed the capacity check.

    Returns:
        Short reason naming public holiday, time off or over capacity.
    """
    for segment in segments:
        if segment.start_date <= day <= segment.end_date:
            if segment.kind == "holiday":
                return "public holiday"
            if segment.kind == "leave":
                return "time off"
            break
    return "over capacity"


def validate_manual_team(
    conn: Connection,
    line_id: int,
    assignments: list[ManualAssignmentIn],
    include_remote: bool = False,
) -> tuple[list[ProposedAssignment], bool]:
    """Validate reviewed manual slots against skills, dates, headcount and daily capacity.

    Partial coverage is a soft warning and never rejected here. Mandatory skill levels,
    capacity, leave, national holidays, date bounds and line headcount are hard guards.

    Args:
        conn: Transaction holding the request lock.
        line_id: Complete line to stage on.
        assignments: Reviewed manual slots with person, dates and FTE.
        include_remote: Explicit confirmation to enable remote work for out-of-region people.

    Returns:
        Normalized proposed assignments and whether remote work must be enabled on the line.

    Raises:
        HTTPException: 404 for unknown line/person, 422 for invalid dates/FTE/headcount,
            409 for a missing mandatory level, double-booking, leave, holidays or
            unconfirmed out-of-region picks.
    """
    unique_ids = list(dict.fromkeys(a.person_id for a in assignments))
    line, pool, _ = _load(conn, line_id, include_remote=True, person_ids=unique_ids)
    if any(pid not in pool for pid in unique_ids):
        raise HTTPException(404, "Person not found.")
    for pid in unique_ids:
        candidate = pool[pid].candidate
        for skill in candidate.skill_matches:
            if skill.required and skill.level < skill.min_level:
                raise HTTPException(
                    409,
                    f"{candidate.person.full_name} is below the required level for {skill.name}.",
                )

    seen_person_day: set[tuple[int, date]] = set()
    day_count: dict[date, int] = defaultdict(int)
    team: list[ProposedAssignment] = []

    for slot in assignments:
        if not (line.start <= slot.start_date <= slot.end_date <= line.end):
            raise HTTPException(
                422, "Every assignment must fall within the request line's date range."
            )
        slot_fte = Decimal(str(slot.fte))
        if slot_fte != slot_fte.quantize(Decimal("0.001")):
            raise HTTPException(422, "FTE supports at most three decimal places.")
        if slot_fte > line.fte:
            raise HTTPException(
                422, f"Each assignment FTE must be between 0 and {line.fte.normalize():f}."
            )
        slot_days = [day for day in line.days if slot.start_date <= day <= slot.end_date]
        if not slot_days:
            raise HTTPException(
                422, "Every assignment must cover at least one customer working day."
            )
        match = pool[slot.person_id]
        person = match.candidate.person
        for day in slot_days:
            if (slot.person_id, day) in seen_person_day:
                raise HTTPException(
                    422, f"{person.full_name} has overlapping assignments on {day.isoformat()}."
                )
            seen_person_day.add((slot.person_id, day))
            free = match.capacity.get(day, Decimal(0))
            if slot_fte > free:
                cause = _unavailability_cause(match.candidate.availability, day)
                raise HTTPException(
                    409,
                    f"{person.full_name} is not available for {slot.fte:g} FTE "
                    f"on {day.isoformat()} ({cause}).",
                )
            day_count[day] += 1
        team.append(
            ProposedAssignment(
                person_id=slot.person_id,
                full_name=person.full_name,
                start_date=slot.start_date,
                end_date=slot.end_date,
                fte=float(slot_fte),
            )
        )

    for day in line.days:
        if day_count[day] > line.headcount:
            raise HTTPException(
                422,
                f"Assignments exceed line demand ({line.headcount} x {line.fte.normalize():f} FTE) "
                f"on {day.isoformat()}.",
            )

    outside = [
        pid
        for pid in unique_ids
        if not line.remote_ok and pool[pid].candidate.person.region_code != line.region
    ]
    if outside and not include_remote:
        raise HTTPException(
            409, "Selected people outside the requested region. Confirm enabling remote work."
        )
    team.sort(key=lambda a: (a.start_date, a.person_id))
    return team, bool(outside) and include_remote
