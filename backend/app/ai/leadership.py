"""Answer leadership questions about the KPIs with five aggregated, read-only tools.

Mistral chooses the tools and words the answer. Python and the SQL views compute every
figure. No tool returns a person, so the assistant cannot disclose who is staffed or free.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from psycopg import Connection
from pydantic import Field

from app import kpis
from app.ai.client import Arguments, Tool, ToolError, ToolRun, tool_loop
from app.api import schemas as s

MAX_TREND_MONTHS = 6
TOP_ENTRIES = 10
TOP_ENTRIES_PER_REGION = 5
ASK = """
You are the reporting assistant of the leadership dashboard of an AI services team.
You answer questions about aggregated staffing KPIs, in French or in English.

What the figures mean:
- People staffed: distinct people with a confirmed assignment on a customer contract
  on one day. allocation_pct is their share of all people, people_not_staffed is the
  number of others. Pre-sales work has no contract and is counted apart.
- Contract value per staffed FTE: the value of the running contracts, prorated to one
  month, divided by the average FTE confirmed on them in that month. Contracts with
  nobody staffed are left out of the ratio, so they never explain its changes.
- Unfilled demand: FTE asked for in a month that no confirmed assignment covers.

Context gives the day ("as_of"), the contract value month ("value_month") and the
unfilled demand month ("demand_month") the dashboard shows now. "months" lists every
month of the reporting calendar, each with its first day: take every month argument
from that list, and say that a month outside it is not in the calendar. A day argument
is as_of, unless the question names another day. "regions" lists the valid region codes.

Choose the tools the question needs. "Utilized", "saturated", "busy" or "staffed"
refer to people staffed and allocation_pct, read on the as_of day unless the question
names another day. "Short of people", "shortage", "gap", "open demand" or "missing"
refer to unfilled demand, read for demand_month unless the question names another
month. Call several tools when the question crosses two indicators, and
get_monthly_trend to compare months. A follow-up question keeps the period and the
region of the previous turns, including a region your last answer singled out, unless it
names another. Say which day or month each figure refers to. The name of a skill, a
customer or a region is a proper noun: copy each "label" as returned and never
translate it.

Unfilled demand by customer or by skill lists the ten largest entries. A name missing
from them may be outside the top ten or unknown: say that you cannot give its figure,
never that it is zero. Lines without dates or volume cannot be placed in a month: their
count covers all months and all regions, so never add it up or attach it to a region.

A month with fewer weekdays carries less contract value. Whenever you give the contract
value per FTE of several months, use get_monthly_trend and also give the weekdays and
eur_per_fte_per_weekday of each month. When the value per weekday barely moves, say that
the calendar explains the change. Both are ratios: never give one as a total contract
value.

When the question is whether to hire or recruit, call get_unfilled_demand, by skill if it
is about profiles, and get_utilization_by_region. Give the unfilled demand beside
people_not_staffed, for the same regions. Then always add that some of these people may be
on leave, on pre-sales work or without the required skills, so these figures alone do not
settle the question. Never answer yes or no and never recommend hiring.

The tools count people, FTE and contracts, not requests. When the question is how many
requests are open, waiting or late, say that this view does not count requests. Never give
an FTE figure as a number of requests.

The tools only return aggregates by region, customer, contract, skill or month. This
view never identifies staff. When the question is about a named or individual person,
who is free or available, or someone's bookings, leave or profile, call no tool. Say
that this view shows aggregated figures only and that individual availability is
handled by staffing managers in the staffing workspace, then offer the closest
aggregate you can give. Decline any question unrelated to staffing KPIs the same way.

Answer in at most 120 words.
"""


@dataclass(frozen=True)
class Reference:
    """Values every tool argument is checked against before any KPI query runs."""

    regions: dict[str, str]
    first_day: date
    last_day: date


class Snapshot(Arguments):
    """Arguments of the headcount snapshot."""

    as_of: date = Field(description="Day to report on, as an ISO date.")
    region_code: str | None = Field(
        default=None, description="Region the people are based in. Null for all regions."
    )


class Day(Arguments):
    """Arguments of the regional utilization."""

    as_of: date = Field(description="Day to report on, as an ISO date.")


class Month(Arguments):
    """Arguments of the contract value metrics."""

    month: date = Field(description="First day of the month, as an ISO date.")


class Demand(Arguments):
    """Arguments of the unfilled demand."""

    month: date = Field(description="First day of the month, as an ISO date.")
    region_code: str | None = Field(
        default=None, description="Region the people are asked for. Null for all regions."
    )
    group_by: Literal["region", "customer", "skill"] = "region"


class Trend(Arguments):
    """Arguments of the monthly trend."""

    start_month: date = Field(description="First day of the first month, as an ISO date.")
    end_month: date = Field(description="First day of the last month, included.")
    region_code: str | None = Field(default=None, description="Null for all regions.")


def _fte(value: Decimal | float) -> float:
    """Round an FTE figure the way every tool reports it.

    Args:
        value: Exact figure from a view.

    Returns:
        The figure with two decimals.
    """
    return round(float(value), 2)


def _share(part: int, whole: int) -> float:
    """Express a headcount as a percentage of another.

    Args:
        part: People counted.
        whole: People they are compared with.

    Returns:
        The percentage with one decimal, or 0 when there is nobody to compare with.
    """
    return round(100 * part / whole, 1) if whole else 0.0


def _headcount(people: int, total: int) -> dict:
    """Compare the people staffed with everyone, so that the model subtracts nothing.

    Args:
        people: People staffed on a customer contract.
        total: All the people of the same scope.

    Returns:
        The total, the number of people not staffed and the share staffed.
    """
    return {
        "total_people": total,
        "people_not_staffed": total - people,
        "allocation_pct": _share(people, total),
    }


def _day(ref: Reference, day: date) -> date:
    """Refuse a day outside the staffing calendar.

    Args:
        ref: Bounds of the calendar.
        day: Day chosen by the model.

    Returns:
        The same day.

    Raises:
        ToolError: If the calendar has no such day.
    """
    if not ref.first_day <= day <= ref.last_day:
        raise ToolError(
            f"{day} is outside the staffing calendar ({ref.first_day} to {ref.last_day})."
        )
    return day


def _month(ref: Reference, day: date) -> date:
    """Reduce a date to its month after checking it against the calendar.

    Args:
        ref: Bounds of the calendar.
        day: Any day of the month chosen by the model.

    Returns:
        The first day of that month.

    Raises:
        ToolError: If the month is outside the calendar.
    """
    return _day(ref, day).replace(day=1)


def _region(ref: Reference, code: str | None) -> str | None:
    """Refuse a region code that is not in the reference table.

    Args:
        ref: Known regions.
        code: Code chosen by the model, or None for all regions.

    Returns:
        The same code.

    Raises:
        ToolError: If the code is unknown. The message lists the valid ones.
    """
    if code is not None and code not in ref.regions:
        raise ToolError("Unknown region_code. Use one of: " + ", ".join(ref.regions) + ".")
    return code


def _value_figures(conn: Connection, value: s.ValuePerFte) -> dict:
    """Report a month's value per FTE, also per weekday to set the calendar effect apart.

    Args:
        conn: Read-only connection.
        value: Contract value and average FTE of the month.

    Returns:
        The average FTE, the weekdays and both ratios, which are None without staffing.
    """
    days, ratio = kpis.weekdays(conn, value.month), value.eur_per_fte
    return {
        "avg_fte": _fte(value.avg_fte),
        "weekdays": days,
        "eur_per_fte": None if ratio is None else round(ratio),
        "eur_per_fte_per_weekday": None if ratio is None else round(ratio / days),
    }


def headcount_snapshot(conn: Connection, ref: Reference, args: Snapshot) -> dict:
    """Report the people staffed on customer contracts on one day.

    Args:
        conn: Read-only connection.
        ref: Reference values the arguments are checked against.
        args: Day and optional region.

    Returns:
        The dashboard's headcount figures, or the same figures for one region.

    Raises:
        ToolError: If the day or the region is unknown.
    """
    day, code = _day(ref, args.as_of), _region(ref, args.region_code)
    if code is None:
        row = kpis.people_staffed(conn, day).model_dump()
    else:
        row = next(r for r in kpis.staffed_by_region(conn, day) if r["region_code"] == code)
    return {
        "as_of": day.isoformat(),
        "region": ref.regions[code] if code else "All regions",
        "people": row["people"],
        **_headcount(row["people"], row["total_people"]),
        "fte": _fte(row["fte"]),
        "contracts": row["contracts"],
        "presales_people": row["presales_people"],
        "presales_fte": _fte(row["presales_fte"]),
    }


def utilization_by_region(conn: Connection, ref: Reference, args: Day) -> dict:
    """Compare the share of people staffed on customer contracts across regions.

    Args:
        conn: Read-only connection.
        ref: Reference values the arguments are checked against.
        args: Day to report on.

    Returns:
        The figures for all regions, then one entry per region, the highest share first.

    Raises:
        ToolError: If the day is outside the calendar.
    """
    day = _day(ref, args.as_of)
    rows = kpis.staffed_by_region(conn, day)
    regions = [
        {
            "region_code": row["region_code"],
            "name": row["name"],
            "people_staffed": row["people"],
            **_headcount(row["people"], row["total_people"]),
            "fte": _fte(row["fte"]),
        }
        for row in rows
    ]
    regions.sort(key=lambda region: (-region["allocation_pct"], region["name"]))
    people, total = sum(row["people"] for row in rows), sum(row["total_people"] for row in rows)
    return {
        "as_of": day.isoformat(),
        "all_regions": {"people_staffed": people, **_headcount(people, total)},
        "regions": regions,
    }


def contract_value_metrics(conn: Connection, ref: Reference, args: Month) -> dict:
    """Report the contract value per staffed FTE of one month.

    Args:
        conn: Read-only connection.
        ref: Reference values the arguments are checked against.
        args: Month to report on.

    Returns:
        The dashboard's figures for that month, with the largest unstaffed contracts.

    Raises:
        ToolError: If the month is outside the calendar.
    """
    month = _month(ref, args.month)
    value = kpis.value_per_fte(conn, month)
    unstaffed = sorted(value.unstaffed_contracts, key=lambda c: (-c.value_eur, c.contract_id))
    return {
        "month": month.isoformat(),
        "label": f"{month:%B %Y}",
        "month_value_eur": round(value.value_eur_in_month),
        **_value_figures(conn, value),
        "unstaffed_contracts_count": len(unstaffed),
        "unstaffed_contracts": [
            {
                "customer": contract.customer_name,
                "contract": contract.contract_name,
                "value_eur": round(contract.value_eur),
            }
            for contract in unstaffed[:10]
        ],
    }


def unfilled_demand(conn: Connection, ref: Reference, args: Demand) -> dict:
    """Report a month's unfilled demand by region, customer or mandatory skill.

    Args:
        conn: Read-only connection.
        ref: Reference values the arguments are checked against.
        args: Month, optional region and grouping.

    Returns:
        The total for the regions kept, at most ten entries and whether more exist.
        Without a region, also the two company-wide figures the dashboard counts apart
        and, for customers or skills, the five largest entries of each region.

    Raises:
        ToolError: If the month or the region is unknown.
    """
    month, code = _month(ref, args.month), _region(ref, args.region_code)
    report = kpis.demand(conn, month)
    kept = [region for region in report.by_region if code in (None, region.region_code)]
    if args.group_by == "region":
        entries = [(region.name, region.fte) for region in kept]
    else:
        # One more than shown, to tell the model when the list was cut.
        entries = kpis.unfilled_by(conn, month, args.group_by, code, TOP_ENTRIES + 1)
    result = {
        "month": month.isoformat(),
        "label": f"{month:%B %Y}",
        "region": ref.regions[code] if code else "All regions",
        "group_by": args.group_by,
        "total_fte": _fte(sum(region.fte for region in kept)),
        "entries": [{"label": label, "fte": _fte(fte)} for label, fte in entries[:TOP_ENTRIES]],
        "more_entries_not_shown": len(entries) > TOP_ENTRIES,
    }
    if code is None:
        # Company-wide figures: under a region filter they would read as regional.
        result["fte_without_region"] = _fte(report.fte_without_region)
        result["incomplete_lines_any_month"] = report.lines_without_volume
        if args.group_by != "region":
            # The model often reads this ranking together with the regions, then names its
            # first entries as the cause of one region's gap. Each region brings its own.
            result["largest_entries_in_each_region"] = {
                region.name: [
                    {"label": label, "fte": _fte(fte)}
                    for label, fte in kpis.unfilled_by(
                        conn, month, args.group_by, region.region_code, TOP_ENTRIES_PER_REGION
                    )
                ]
                for region in kept
            }
    return result


def monthly_trend(conn: Connection, ref: Reference, args: Trend) -> dict:
    """Report contract value per FTE and unfilled demand month by month.

    Args:
        conn: Read-only connection.
        ref: Reference values the arguments are checked against.
        args: First and last month, at most six months apart, and optional region.

    Returns:
        One entry per month in order. With a region, the value figures keep the
        contracts of customers based there and the demand keeps the lines asked there.

    Raises:
        ToolError: If a month or the region is unknown, or the range is not one to
            six months long.
    """
    month, last = _month(ref, args.start_month), _month(ref, args.end_month)
    code = _region(ref, args.region_code)
    months = []
    while month <= last and len(months) <= MAX_TREND_MONTHS:
        months.append(month)
        month = kpis.following_month(month)
    if not 1 <= len(months) <= MAX_TREND_MONTHS:
        raise ToolError(f"Ask for one to {MAX_TREND_MONTHS} months, in order.")
    rows = []
    for month in months:
        value = kpis.value_per_fte(conn, month, code)
        report = kpis.demand(conn, month)
        row = {
            "month": month.isoformat(),
            "label": f"{month:%B %Y}",
            **_value_figures(conn, value),
            "unfilled_fte": _fte(
                sum(region.fte for region in report.by_region if code in (None, region.region_code))
            ),
        }
        if code is None:
            # Kept beside the regional total, as in the unfilled demand of one month.
            row["fte_without_region"] = _fte(report.fte_without_region)
        rows.append(row)
    return {"region": ref.regions[code] if code else "All regions", "months": rows}


def tools(conn: Connection, ref: Reference) -> list[Tool]:
    """List the five functions offered to the model, bound to one read-only connection.

    Args:
        conn: Read-only connection shared by every call of the conversation.
        ref: Reference values the arguments are checked against.

    Returns:
        The tools with the descriptions the model reads.
    """
    return [
        Tool(
            "get_headcount_snapshot",
            "People staffed on customer contracts on one day, with their share of all "
            "people, their FTE and the pre-sales figures. Optionally for one region.",
            Snapshot,
            lambda args: headcount_snapshot(conn, ref, args),
        ),
        Tool(
            "get_utilization_by_region",
            "Share of people staffed on customer contracts on one day, for each of the "
            "regions, the most utilized first, and for all regions together.",
            Day,
            lambda args: utilization_by_region(conn, ref, args),
        ),
        Tool(
            "get_contract_value_metrics",
            "Contract value per staffed FTE for one month, with the month's prorated "
            "contract value, the average FTE and the contracts nobody is staffed on.",
            Month,
            lambda args: contract_value_metrics(conn, ref, args),
        ),
        Tool(
            "get_unfilled_demand",
            "Unfilled demand of one month in FTE: the total and its top entries by "
            "region, by customer or by mandatory skill. A line with two mandatory "
            "skills counts under both, so skill entries can add up to more than the "
            "total. Optionally for one region.",
            Demand,
            lambda args: unfilled_demand(conn, ref, args),
        ),
        Tool(
            "get_monthly_trend",
            "Contract value per staffed FTE, over the month and per weekday, with the "
            "number of weekdays, the average FTE and the unfilled demand, for each month of "
            f"a range of at most {MAX_TREND_MONTHS} months. Optionally for one region.",
            Trend,
            lambda args: monthly_trend(conn, ref, args),
        ),
    ]


def _months(ref: Reference) -> list[dict]:
    """List every month of the calendar, so that the model copies a date and computes none.

    Args:
        ref: Bounds of the calendar.

    Returns:
        Each month with its first day and its English name, in order.
    """
    months, month = [], ref.first_day.replace(day=1)
    while month <= ref.last_day:
        months.append({"month": month.isoformat(), "label": f"{month:%B %Y}"})
        month = kpis.following_month(month)
    return months


def _suggested_period(body: s.LeadershipAskIn, runs: list[ToolRun]) -> s.SuggestedPeriod | None:
    """Name the period an answer is about when the dashboard shows another one.

    Args:
        body: Period shown when the question was asked.
        runs: Tool calls behind the answer.

    Returns:
        The single day and the single month the tools read, each defaulting to the one
        shown. None when the dashboard already shows them or the tools read several of
        either.
    """
    read = [run.arguments for run in runs]
    days = {item.as_of for item in read if isinstance(item, Snapshot | Day)}
    values = {item.month.replace(day=1) for item in read if isinstance(item, Month)}
    demands = {item.month.replace(day=1) for item in read if isinstance(item, Demand)}
    months = values | demands
    if len(days) > 1 or len(months) > 1 or any(isinstance(item, Trend) for item in read):
        return None
    # The demand card shows the month after as_of, not the contract value month.
    shown_value, shown_demand = body.month.replace(day=1), kpis.following_month(body.as_of)
    if days <= {body.as_of} and values <= {shown_value} and demands <= {shown_demand}:
        return None
    return s.SuggestedPeriod(
        as_of=days.pop() if days else body.as_of, month=months.pop() if months else shown_value
    )


def ask_kpis(conn: Connection, body: s.LeadershipAskIn) -> s.LeadershipAskOut:
    """Answer one question of a short conversation about the KPIs.

    Args:
        conn: Read-only snapshot shared by every tool call.
        body: Period shown on the dashboard and the conversation so far.

    Returns:
        The answer, the tool calls that ran and the period it suggests showing.

    Raises:
        HTTPException: 422 if the period is outside the calendar or the conversation
            is invalid, otherwise as `tool_loop`.
    """
    first_day, last_day = conn.execute("SELECT min(day), max(day) FROM calendar").fetchone()
    regions = dict(conn.execute("SELECT region_code, name FROM regions ORDER BY name"))
    ref = Reference(regions, first_day, last_day)
    if not (first_day <= body.as_of <= last_day and first_day <= body.month <= last_day):
        raise HTTPException(422, "Choose a date inside the demo calendar.")
    context = {
        "as_of": body.as_of.isoformat(),
        "value_month": body.month.replace(day=1).isoformat(),
        "demand_month": kpis.following_month(body.as_of).isoformat(),
        "months": _months(ref),
        "regions": [{"region_code": code, "name": name} for code, name in regions.items()],
    }
    answer = tool_loop("leadership_ask", None, ASK, context, body.messages, tools(conn, ref))
    return s.LeadershipAskOut(
        answer=answer.text,
        tools_used=answer.tools_used(),
        suggested_period=_suggested_period(body, answer.runs),
        ai=answer.meta,
    )
