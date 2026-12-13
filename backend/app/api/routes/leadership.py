"""Leadership reporting from the confirmed plan, at an explicit date."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app.access import require_role, today
from app.api.identity import UserId
from app.api.schemas import (
    Kpis,
    PeopleStaffed,
    RegionDemand,
    UnfilledDemand,
    UnstaffedContract,
    ValuePerFte,
)
from app.db import connect

router = APIRouter(tags=["leadership"])


def following_month(day: date) -> date:
    """Advance to the next reporting month.

    Args:
        day: Any date in the reference month.

    Returns:
        The first day of the following month, including across year boundaries.

    Raises:
        OverflowError: If the next month falls beyond the supported calendar.
    """
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def weekdays(conn: Connection, month: date) -> int:
    """Count the weekdays used to normalize monthly staffing figures.

    Args:
        conn: Connection to the reporting calendar.
        month: First day of the reporting month.

    Returns:
        The number of Mondays through Fridays, including public holidays.

    Raises:
        HTTPException: 422 if the calendar contains no weekdays for the month.
    """
    count = conn.execute(
        "SELECT count(*) FROM calendar WHERE is_weekday AND day >= %s AND day < %s",
        (month, following_month(month)),
    ).fetchone()[0]
    if not count:
        raise HTTPException(422, "Choose a month inside the demo calendar.")
    return count


def value_per_fte(conn: Connection, month: date) -> ValuePerFte:
    """Divide the month's prorated contract value by average confirmed FTE.

    Args:
        conn: Connection reading the monthly contract view and calendar.
        month: First day of the selected value month.

    Returns:
        The ratio, its inputs and a separate list of contracts without bookings.
        The ratio is None when no contract has confirmed staffing.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    days = weekdays(conn, month)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT * FROM monthly_contracts WHERE month=%s ORDER BY customer_name, contract_id",
            (month,),
        ).fetchall()
    value = sum((r["month_value"] for r in rows if r["fte_days"]), Decimal(0))
    average = sum((r["fte_days"] for r in rows), Decimal(0)) / days
    return ValuePerFte(
        month=month,
        eur_per_fte=value / average if average else None,
        value_eur_in_month=value,
        avg_fte=average,
        unstaffed_contracts=[UnstaffedContract(**r) for r in rows if not r["fte_days"]],
    )


def demand_by_region(conn: Connection, month: date) -> tuple[list[RegionDemand], Decimal]:
    """Convert uncovered FTE-days to monthly FTE, including lines awaiting a region.

    Args:
        conn: Connection reading demand and the reporting calendar.
        month: First day of the month following the reference date.

    Returns:
        Regions ordered by shortfall and the separate shortfall without a region.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    days = weekdays(conn, month)
    # Keep both regions with no shortfall and demand with no region.
    rows = conn.execute(
        """SELECT region_code, name, coalesce(sum(missing_fte), 0) / %s AS fte
           FROM regions FULL JOIN (
               SELECT region_code, missing_fte FROM unfilled_demand WHERE day >= %s AND day < %s
           ) d USING (region_code)
           GROUP BY region_code, name ORDER BY fte DESC, name""",
        (days, month, following_month(month)),
    )
    regions = []
    without_region = Decimal(0)
    for code, name, fte in rows:
        if code is None:
            without_region = fte
        else:
            regions.append(RegionDemand(region_code=code, name=name, fte=fte))
    return regions, without_region


def demand(conn: Connection, month: date) -> UnfilledDemand:
    """Report next month's shortfall alongside lines that cannot be quantified.

    Args:
        conn: Connection reading demand and the reporting calendar.
        month: First day of the month following the reference date.

    Returns:
        Monthly demand and a count of active lines missing dates or volume across all months.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    regions, _ = demand_by_region(conn, month)
    missing = conn.execute(
        """SELECT count(*) FROM request_lines JOIN staffing_requests USING(request_id)
           WHERE status<>'cancelled' AND
                 (headcount IS NULL OR fte IS NULL OR start_date IS NULL OR end_date IS NULL)"""
    ).fetchone()[0]
    return UnfilledDemand(month=month, by_region=regions, lines_without_volume=missing)


@router.get("/kpis")
def get_kpis(user_id: UserId, as_of: date | None = None, month: date | None = None) -> Kpis:
    """Read headcount, contract value and unfilled demand from one database snapshot.

    Args:
        user_id: Leadership user or staffing manager.
        as_of: Day for headcount and reference for next month's demand.
            Defaults to the application date.
        month: Any date in the contract value month. Defaults to the month of as_of.

    Returns:
        All three indicators calculated from the current plan and confirmed bookings.

    Raises:
        HTTPException: If access is denied or a reporting period is outside the calendar.
    """
    with connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        require_role(conn, user_id, "leadership", "staffing_manager")
        day = as_of or today(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            people = cur.execute("SELECT * FROM people_staffed WHERE day=%s", (day,)).fetchone()
        if people is None:
            raise HTTPException(422, "Choose a date inside the demo calendar.")
        return Kpis(
            as_of=day,
            people_staffed=PeopleStaffed(**people),
            value_per_fte=value_per_fte(conn, (month or day).replace(day=1)),
            unfilled_demand=demand(conn, following_month(day)),
        )
