"""Read-only what-if simulations on one request line, for the staffing manager's explorer.

Each function reuses the staffing solver with one constraint relaxed and returns
JSON-ready facts for Mistral to compare. Nothing here writes to the database: the
caller runs them on a read-only snapshot.
"""

from datetime import timedelta

from psycopg import Connection
from psycopg.rows import dict_row

from app import concessions, matching
from app.api import schemas as s
from app.request_dates import contract_warning

# A part-timer under the line's rate has no free day at all and is never a near miss.
UNAVAILABLE = {
    "booked": "booked on other work",
    "partly_booked": "partly booked on other work",
    "leave": "on leave",
    "holiday": "public holiday",
}


def profiles(conn: Connection, person_ids: set[int]) -> dict[int, dict]:
    """Read what the model may say about the people a simulation brings up.

    Args:
        conn: Read-only connection.
        person_ids: People named by a simulation.

    Returns:
        Name, title, seniority, location and biography by person id.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            """SELECT p.person_id, p.full_name AS name, p.job_title, p.seniority, p.city,
                      g.name AS region, p.bio
               FROM people p
               JOIN countries c USING (country_code)
               JOIN regions g USING (region_code)
               WHERE p.person_id = ANY(%s)
               ORDER BY p.person_id""",
            (sorted(person_ids),),
        ).fetchall()
    return {row.pop("person_id"): row for row in rows}


def coverage_pct(covered_fte_days: float, demand_fte_days: float) -> int:
    """Express projected coverage like the staffing options do.

    Args:
        covered_fte_days: FTE-days a projected team covers.
        demand_fte_days: FTE-days the line asks for.

    Returns:
        A whole percentage that only reaches 100 when nothing is left uncovered.
    """
    if covered_fte_days >= demand_fte_days:
        return 100
    return min(99, round(100 * covered_fte_days / demand_fte_days))


def best_coverage(options: list[s.StaffingOption]) -> int:
    """Read the highest coverage among the teams the solver found.

    Args:
        options: Feasible teams, possibly none.

    Returns:
        The best percentage, or 0 when nobody can contribute.
    """
    return max((option.coverage_pct for option in options), default=0)


def periods(uncovered: list[s.UncoveredPeriod]) -> list[dict]:
    """Describe the periods a team leaves open.

    Args:
        uncovered: Periods computed by the solver.

    Returns:
        First day, last day and missing FTE of each period.
    """
    return [
        {"from": gap.start_date.isoformat(), "to": gap.end_date.isoformat(), "missing_fte": gap.fte}
        for gap in uncovered
    ]


def _teams(conn: Connection, options: list[s.StaffingOption]) -> dict:
    """Describe the solver's teams and the profiles behind them.

    Args:
        conn: Read-only connection for the biographies.
        options: Feasible teams, possibly none.

    Returns:
        The best coverage, each team with who covers which dates, and every person
        named once with their biography.
    """
    people = profiles(conn, {a.person_id for option in options for a in option.assignments})
    return {
        "best_coverage_pct": best_coverage(options),
        "teams": [
            {
                "title": option.title,
                "coverage_pct": option.coverage_pct,
                "short_fte_days": option.short_days,
                "uncovered": periods(option.uncovered),
                "assignments": [
                    {
                        "name": a.full_name,
                        "from": a.start_date.isoformat(),
                        "to": a.end_date.isoformat(),
                        "fte": a.fte,
                    }
                    for a in option.assignments
                ],
            }
            for option in options
        ],
        "profiles": list(people.values()),
    }


def current(conn: Connection, line: s.RequestLine) -> dict:
    """Describe what the line's own dates, levels and region policy allow today.

    Args:
        conn: Read-only connection.
        line: Complete line under review.

    Returns:
        The teams the solver finds without relaxing anything.

    Raises:
        HTTPException: 422 if the request is cancelled or the period has no working day.
    """
    return _teams(conn, matching.options(conn, line.line_id))


def remote(conn: Connection, line: s.RequestLine) -> dict:
    """Simulate staffing the line with people from every region.

    Args:
        conn: Read-only connection.
        line: Complete line under review.

    Returns:
        The teams found once the region requirement is lifted, with the regions of
        the people involved, and whether the line already allows remote work.
    """
    return {
        "remote_already_allowed": line.remote_ok,
        **_teams(conn, matching.options(conn, line.line_id, include_remote=True)),
    }


def date_shift(
    conn: Connection, request: s.RequestDetail, line: s.RequestLine, shift_weeks: int
) -> dict:
    """Simulate the line moved by whole weeks, keeping its length and requirements.

    Args:
        conn: Read-only connection.
        request: Request that owns the line, for its contract window.
        line: Complete line under review.
        shift_weeks: Weeks to move both dates by, earlier when negative.

    Returns:
        The moved dates, whether they leave the contract window (None without a
        contract) and the teams the solver finds for them.

    Raises:
        HTTPException: 422 if the moved period leaves the staffing calendar.
    """
    days = 7 * shift_weeks
    start = line.start_date + timedelta(days=days)
    end = line.end_date + timedelta(days=days)
    contract = request.contract
    window = (contract.start_date, contract.end_date) if contract else None
    warning = contract_warning(window, start, end)
    return {
        "shift_weeks": shift_weeks,
        "new_start_date": start.isoformat(),
        "new_end_date": end.isoformat(),
        # None, not False: without a contract, "inside the contract" would mean nothing.
        "exceeds_contract": warning is not None if window else None,
        "contract_warning": warning,
        **_teams(conn, matching.options(conn, line.line_id, shift_days=days)),
    }


def _variant(variant: s.ConcessionVariant, people: dict[int, dict]) -> dict:
    """Describe one computed concession with level names instead of numbers.

    Args:
        variant: Lowered level or split, with its projected team.
        people: Profiles of the projected teams by person id.

    Returns:
        What changes, the projected coverage and who the change brings in.
    """
    names = [people[a.person_id]["name"] for a in variant.assignments]
    described = {
        "covered_fte_days": variant.covered_fte_days,
        "demand_fte_days": variant.demand_fte_days,
        "coverage_pct": coverage_pct(variant.covered_fte_days, variant.demand_fte_days),
        "uncovered": periods(variant.uncovered),
    }
    if variant.kind == "split":
        roles = [
            {
                "person": name,
                "owns": [
                    f"{skill.name} ({s.SKILL_LEVELS[skill.min_level]})" for skill in part.skills
                ],
            }
            for part, name in zip(variant.parts, names, strict=True)
        ]
        return {"kind": "split_role", "roles": roles, **described}
    return {
        "kind": "lower_level",
        "skill": variant.skill_name,
        "required_level": s.SKILL_LEVELS[variant.from_level],
        "lowered_level": s.SKILL_LEVELS[variant.to_level],
        "people": list(dict.fromkeys(names)),
        **described,
    }


def concession_variants(conn: Connection, request: s.RequestDetail, line: s.RequestLine) -> dict:
    """Simulate lowering one mandatory level or sharing the seat between two roles.

    Args:
        conn: Read-only connection.
        request: Request that owns the line.
        line: Complete line under review.

    Returns:
        The variants that unlock coverage, without the one the account lead declined,
        the profiles they bring in and, when no concession can be sent to the account
        lead right now, the reason why.
    """
    variants = concessions.undecided(line, concessions.variants(conn, line))
    people = profiles(conn, {a.person_id for v in variants for a in v.assignments})
    described = [_variant(variant, people) for variant in variants]
    blocker = concessions.blocker(conn, request, line)
    if blocker is None and not variants:
        blocker = "No concession adds coverage."
    return {
        "best_coverage_pct": max((v["coverage_pct"] for v in described), default=0),
        "variants": described,
        "can_be_sent_to_account_lead": blocker is None,
        "why_not": blocker,
        "profiles": list(people.values()),
    }


def near_misses(conn: Connection, line: s.RequestLine, include_remote: bool) -> dict:
    """Inspect the people a single constraint keeps off the line.

    Args:
        conn: Read-only connection.
        line: Complete line under review.
        include_remote: Also look in other regions.

    Returns:
        At most five people, each with the one constraint they miss, when they are
        unavailable or which skill is one level short, and their biography.
    """
    misses = matching.near_misses(conn, line.line_id, include_remote)
    people = profiles(conn, {miss.candidate.person.person_id for miss in misses})
    found = []
    for miss in misses:
        candidate = miss.candidate
        entry = {
            **people[candidate.person.person_id],
            "constraint_missed": miss.reason,
            "free_days": candidate.free_days,
            "working_days": candidate.total_days,
            # Subtracted here so that the model quotes the figure instead of computing it.
            "days_not_free": candidate.total_days - candidate.free_days,
        }
        if miss.skill:
            entry["skill"] = miss.skill.name
            entry["level"] = s.SKILL_LEVELS[miss.skill.level]
            entry["required_level"] = s.SKILL_LEVELS[miss.skill.min_level]
        else:
            entry["unavailable"] = [
                {
                    "from": segment.start_date.isoformat(),
                    "to": segment.end_date.isoformat(),
                    "why": UNAVAILABLE[segment.kind],
                }
                for segment in miss.blocked
            ]
        found.append(entry)
    return {"include_remote": include_remote, "near_misses": found}
