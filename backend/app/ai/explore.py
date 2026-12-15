"""Let a staffing manager explore trade-offs on one hard line with four simulations.

Mistral chooses which constraint to relax and compares the results. Each simulation is
the staffing solver run on a read-only snapshot. Nothing is applied: the answer is
advice, and the levers returned are shortcuts to the existing, human-approved flows.
"""

from typing import Literal

from psycopg import Connection
from pydantic import Field

from app import simulations
from app.ai.client import Arguments, Tool, ToolRun, tool_loop
from app.api import schemas as s

EXPLORE = """
You help a staffing manager weigh the options on one staffing need that is hard to
fill. Context describes the request and the need ("line"). "booked" says how much of
the need confirmed assignments cover today. "feasible_today" is the best the staffing
solver could build today under the line's own dates, levels and region: it is a
possibility, not a booking.

Each tool runs the solver with one constraint relaxed and changes nothing:
- simulate_remote lifts the region requirement.
- simulate_date_shift moves both dates by whole weeks, up to four weeks either way.
  Call it once per shift you want to try.
- simulate_concessions lowers one mandatory skill by one level, or shares a full-time
  seat between two half-time roles.
- inspect_near_misses lists the people a single constraint keeps off the need.

Run the simulations the question names. When it asks to compare options, or for the
best or the safest one, without naming them, run simulate_remote, simulate_concessions
and simulate_date_shift before answering. Unless the question names a shift, try only
two: 2 weeks later and 2 weeks earlier. You have eight simulations per question.

Each simulation starts from the need as it stands and relaxes one constraint only. Two
levers cannot be combined: when asked for a joint scenario, say that it cannot be
simulated here and give each result on its own, without moving people or figures from
one result to another. The tools only work on this need ("line_id"): when asked about
another need, run nothing and say that this panel covers this need only.

Compare the options on coverage first. Each simulation returns the best coverage it
reaches ("best_coverage_pct") and its change against what is feasible today, in
percentage points ("coverage_change_points"): positive is a gain, zero brings nothing,
negative is worse. Mention every option that ran, with its coverage and the periods it leaves
uncovered. Then say what each one costs the customer: remote work, moved dates and a
date outside the contract ("exceeds_contract"), a lower level or a shared seat, and
handovers. When "exceeds_contract" is null the request has no contract: do not mention
one. For a concession that adds coverage, say whether it can be sent to the account lead
now and, when it cannot, why. Name the people an option brings in and say in a few
words why they fit the work, using only what their biography states. Say plainly when a
lever brings nothing. When asked about near misses, name every person returned with the one
constraint each misses.

Your recommendation is advice. Nothing is applied from this panel: never say that
something was changed, booked or sent. When asked to book, replace or send, say that
the manager does it in the staffing workspace, by choosing and confirming a team. Only
a change of dates or levels needs the account lead's decision. When asked to draft a
note for the account lead, write a short message the manager can send, with the
options and their figures.

Write coverage with its sign, like 75% coverage. Answer in at most 170 words: one or
two factual sentences per option. Do not add a closing recommendation; let the staffing
manager decide which trade-off to pursue with the account lead.
"""


class NoArguments(Arguments):
    """A simulation that takes no argument."""


class Shift(Arguments):
    """Arguments of the date shift."""

    # Zero would simulate the current dates, so it is not among the allowed values.
    shift_weeks: Literal[-4, -3, -2, -1, 1, 2, 3, 4] = Field(
        description="Weeks to move both dates by. Negative is earlier."
    )


class NearMisses(Arguments):
    """Arguments of the near-miss inspection."""

    include_remote: bool = Field(default=False, description="Also look in other regions.")


def _compared(result: dict, baseline: int) -> dict:
    """Add the comparison with what is feasible today, so that the model never subtracts.

    Args:
        result: Simulation that reports its best coverage.
        baseline: Best coverage percentage under the line's own constraints.

    Returns:
        The same result, starting with that baseline and the signed change in points.
    """
    change = result["best_coverage_pct"] - baseline
    return {"feasible_today_pct": baseline, "coverage_change_points": change, **result}


def tools(
    conn: Connection, request: s.RequestDetail, line: s.RequestLine, baseline: int
) -> list[Tool]:
    """List the four simulations, all bound to the line named in the URL.

    The model never chooses the line: no tool takes a line or a request id.

    Args:
        conn: Read-only snapshot shared by every simulation.
        request: Request that owns the line.
        line: Complete line under review.
        baseline: Best coverage percentage under the line's own constraints.

    Returns:
        The tools with the descriptions the model reads.
    """
    return [
        Tool(
            "simulate_remote",
            "Teams the solver finds for this need when people from every region are "
            "allowed, with their coverage and the profiles involved.",
            NoArguments,
            lambda args: _compared(simulations.remote(conn, line), baseline),
        ),
        Tool(
            "simulate_date_shift",
            "Teams the solver finds when the need keeps its length but starts "
            "shift_weeks weeks later (or earlier when negative), and whether the moved "
            "dates leave the contract window, when there is a contract.",
            Shift,
            lambda args: _compared(
                simulations.date_shift(conn, request, line, args.shift_weeks), baseline
            ),
        ),
        Tool(
            "simulate_concessions",
            "Coverage unlocked by lowering one mandatory skill by one level or by "
            "sharing the seat between two half-time roles, with the profiles each "
            "variant brings in and whether it can be sent to the account lead now.",
            NoArguments,
            lambda args: _compared(simulations.concession_variants(conn, request, line), baseline),
        ),
        Tool(
            "inspect_near_misses",
            "Up to five people a single constraint keeps off this need: either they "
            "meet every mandatory level and are free on some days but not all, or they "
            "are free every day and one mandatory skill is one level short.",
            NearMisses,
            lambda args: simulations.near_misses(conn, line, args.include_remote),
        ),
    ]


def _context(conn: Connection, request: s.RequestDetail, line: s.RequestLine, now: dict) -> dict:
    """Describe the request, the line and its current options for the model.

    Args:
        conn: Read-only connection, for the region's name.
        request: Request that owns the line.
        line: Complete line under review.
        now: What the solver finds without relaxing anything.

    Returns:
        JSON-ready reference data. The original message is user text, sent as data.
    """
    region = conn.execute(
        "SELECT name FROM regions WHERE region_code = %s", (line.region_code,)
    ).fetchone()[0]
    booked = {a.assignment_id for a in line.assignments}
    contract = request.contract
    return {
        "request": {
            "title": request.title,
            "customer": request.customer.name,
            "engagement_type": request.engagement_type,
            "status": request.status,
            "original_message": request.raw_text,
            "contract": contract.model_dump(mode="json", exclude={"contract_id", "value_eur"})
            if contract
            else None,
        },
        "line": {
            "line_id": line.line_id,
            "label": line.label,
            "headcount": line.headcount,
            "fte": line.fte,
            "start_date": line.start_date.isoformat(),
            "end_date": line.end_date.isoformat(),
            "working_days": line.working_days,
            "region": region,
            "remote_allowed": line.remote_ok,
            "skills": [
                {
                    "name": skill.name,
                    "level": s.SKILL_LEVELS[skill.min_level],
                    "mandatory": skill.required,
                }
                for skill in line.skills
            ],
            "assignments": [
                {
                    "name": a.person.full_name,
                    "from": a.start_date.isoformat(),
                    "to": a.end_date.isoformat(),
                    "fte": a.fte,
                    "status": a.status,
                }
                for a in line.assignments
            ],
            # What is really staffed: only confirmed assignments count.
            "booked": {
                "state": line.staffing.state,
                "coverage_pct": simulations.coverage_pct(
                    line.staffing.covered_fte_days, line.staffing.demand_fte_days
                ),
                "uncovered": simulations.periods(line.uncovered),
            },
            "conflicts": [
                {
                    "name": conflict.person.full_name,
                    "from": conflict.start_date.isoformat(),
                    "to": conflict.end_date.isoformat(),
                    "cause": conflict.conflicting_request_title,
                }
                for conflict in request.conflicts
                if conflict.assignment_id in booked
            ],
        },
        "feasible_today": now,
    }


def levers(line: s.RequestLine, baseline: int, runs: list[ToolRun]) -> list[s.Lever]:
    """Decide in code which shortcuts are worth showing after the simulations.

    A lever is listed only when its simulation ran, beats the coverage the line has
    today and reaches the highest coverage of all the simulations that ran. The
    account lead comes up when that lever is moving the dates, or a concession that
    cannot be sent through its own flow yet, or when nothing beats today's coverage.

    Args:
        line: Line under review.
        baseline: Best coverage percentage under the line's own constraints.
        runs: Simulations that ran, with the results the model read.

    Returns:
        Levers in a fixed order, without duplicates.
    """
    reached: dict[str, int] = {}
    sendable = False
    for run in runs:
        if run.name == "inspect_near_misses":
            continue
        reached[run.name] = max(reached.get(run.name, 0), run.result["best_coverage_pct"])
        if run.name == "simulate_concessions":
            sendable = run.result["can_be_sent_to_account_lead"]
    top = max(reached.values(), default=0)
    helps = top > baseline
    remote = helps and not line.remote_ok and reached.get("simulate_remote") == top
    shift = helps and reached.get("simulate_date_shift") == top
    concession = helps and reached.get("simulate_concessions") == top
    nothing_helps = bool(reached) and not helps
    found: list[s.Lever] = []
    if remote:
        found.append("enable_remote")
    if shift:
        found.append("shift_dates")
    if concession and sendable:
        found.append("concession")
    if shift or (concession and not sendable) or nothing_helps:
        found.append("ask_lead")
    return found


def explore_line(
    conn: Connection, request: s.RequestDetail, line: s.RequestLine, body: s.ExploreLineIn
) -> s.ExploreLineOut:
    """Answer one question of a short conversation about a line's trade-offs.

    Args:
        conn: Read-only snapshot shared by every simulation.
        request: Request that owns the line.
        line: Complete line named in the URL.
        body: Conversation so far, ending with the question.

    Returns:
        The answer, the simulations that ran and the levers they support.

    Raises:
        HTTPException: 422 if the line cannot be matched or the conversation is
            invalid, otherwise as `tool_loop`.
    """
    now = simulations.current(conn, line)
    answer = tool_loop(
        "staffing_explore",
        request.request_id,
        EXPLORE,
        _context(conn, request, line, now),
        body.messages,
        tools(conn, request, line, now["best_coverage_pct"]),
    )
    return s.ExploreLineOut(
        answer=answer.text,
        tools_used=answer.tools_used(),
        suggested_levers=levers(line, now["best_coverage_pct"], answer.runs),
        ai=answer.meta,
    )
