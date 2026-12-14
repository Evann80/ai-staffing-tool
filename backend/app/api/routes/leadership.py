"""Leadership reporting from the confirmed plan, at an explicit date."""

from collections import defaultdict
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
    RegionDemandDriver,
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


def demand(conn: Connection, month: date) -> UnfilledDemand:
    """Convert uncovered FTE-days to monthly FTE, including lines awaiting a region.

    Args:
        conn: Connection reading demand and the reporting calendar.
        month: First day of the month following the reference date.

    Returns:
        Regions ordered by shortfall, FTE without a region and the count of active
        lines missing dates or volume across all months.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    days = weekdays(conn, month)
    next_month = following_month(month)
    # Keep both regions with no shortfall and demand with no region.
    rows = conn.execute(
        """SELECT region_code, name, coalesce(sum(missing_fte), 0) / %s AS fte
           FROM regions FULL JOIN (
               SELECT region_code, missing_fte FROM unfilled_demand WHERE day >= %s AND day < %s
           ) d USING (region_code)
           GROUP BY region_code, name ORDER BY fte DESC, name""",
        (days, month, next_month),
    ).fetchall()
    drivers_by_region: dict[str, list[RegionDemandDriver]] = defaultdict(list)
    with conn.cursor(row_factory=dict_row) as cur:
        driver_rows = cur.execute(
            """SELECT u.region_code, r.request_id, r.title, c.name AS customer_name,
                      r.status, sum(u.missing_fte) / %s AS fte
               FROM unfilled_demand u
               JOIN request_lines l USING (line_id)
               JOIN staffing_requests r USING (request_id)
               JOIN customers c USING (customer_id)
               WHERE u.day >= %s AND u.day < %s AND u.region_code IS NOT NULL AND u.missing_fte > 0
               GROUP BY u.region_code, r.request_id, r.title, c.name, r.status
               HAVING sum(u.missing_fte) > 0
               ORDER BY fte DESC, r.request_id""",
            (days, month, next_month),
        ).fetchall()
    for row in driver_rows:
        code = row.pop("region_code")
        drivers_by_region[code].append(RegionDemandDriver(**row))

    regions = []
    without_region = Decimal(0)
    for code, name, fte in rows:
        if code is None:
            without_region = fte
        else:
            regions.append(
                RegionDemand(
                    region_code=code,
                    name=name,
                    fte=fte,
                    drivers=drivers_by_region.get(code, []),
                )
            )
    missing = conn.execute(
        """SELECT count(*) FROM request_lines JOIN staffing_requests USING(request_id)
           WHERE status<>'cancelled' AND
                 (headcount IS NULL OR fte IS NULL OR start_date IS NULL OR end_date IS NULL)"""
    ).fetchone()[0]
    return UnfilledDemand(
        month=month,
        by_region=regions,
        fte_without_region=without_region,
        lines_without_volume=missing,
    )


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
