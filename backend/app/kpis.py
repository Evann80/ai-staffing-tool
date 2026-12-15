"""KPI figures read from the SQL views, shared by the dashboard and the assistant's tools.

Every figure comes from `people_staffed`, `monthly_contracts` or `unfilled_demand`, at an
explicit day or month. FTE is an allocation rate, so months are weighted by weekdays.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app.api.schemas import (
    PeopleStaffed,
    RegionDemand,
    RegionDemandDriver,
    UnfilledDemand,
    UnstaffedContract,
    ValuePerFte,
)

# Unfilled demand of a month by customer or by mandatory skill, largest first. A line
# with two mandatory skills counts under both, so the skill rows can exceed the total.
UNFILLED_BY = {
    "customer": """
        SELECT c.name AS label, sum(u.missing_fte) / %(days)s AS fte
        FROM unfilled_demand u
        JOIN request_lines l USING (line_id)
        JOIN staffing_requests r USING (request_id)
        JOIN customers c USING (customer_id)
        WHERE u.day >= %(start)s AND u.day < %(end)s AND u.region_code IS NOT NULL
          AND (%(region)s::text IS NULL OR u.region_code = %(region)s)
        GROUP BY c.name HAVING sum(u.missing_fte) > 0
        ORDER BY fte DESC, label LIMIT %(limit)s""",
    "skill": """
        SELECT s.name AS label, sum(u.missing_fte) / %(days)s AS fte
        FROM unfilled_demand u
        JOIN line_skills ls ON ls.line_id = u.line_id AND ls.required
        JOIN skills s USING (skill_id)
        WHERE u.day >= %(start)s AND u.day < %(end)s AND u.region_code IS NOT NULL
          AND (%(region)s::text IS NULL OR u.region_code = %(region)s)
        GROUP BY s.name HAVING sum(u.missing_fte) > 0
        ORDER BY fte DESC, label LIMIT %(limit)s""",
}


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


def people_staffed(conn: Connection, day: date) -> PeopleStaffed | None:
    """Read who is staffed on customer contracts on one day, across all regions.

    Args:
        conn: Connection reading the headcount view.
        day: Reference day.

    Returns:
        The figures of the dashboard, or None when the day is outside the calendar.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute("SELECT * FROM people_staffed WHERE day=%s", (day,)).fetchone()
    return PeopleStaffed(**row) if row else None


def staffed_by_region(conn: Connection, day: date) -> list[dict]:
    """Split the day's headcount by the region each person is based in.

    The counts follow the `people_staffed` view: confirmed work on non-cancelled
    requests, with pre-sales counted apart. Each person belongs to one region, so the
    regional people and FTE add up to the view's totals.

    Args:
        conn: Connection reading confirmed work and the staff directory.
        day: Reference day.

    Returns:
        One row per region, in name order, with `people`, `total_people`, `fte`,
        `contracts`, `presales_people` and `presales_fte`.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            """
            SELECT g.region_code, g.name,
                   count(DISTINCT p.person_id) AS total_people,
                   count(DISTINCT w.person_id) FILTER (WHERE w.contract_id IS NOT NULL) AS people,
                   coalesce(sum(w.fte) FILTER (WHERE w.contract_id IS NOT NULL), 0) AS fte,
                   count(DISTINCT w.contract_id) AS contracts,
                   count(DISTINCT w.person_id) FILTER (WHERE w.contract_id IS NULL)
                       AS presales_people,
                   coalesce(sum(w.fte) FILTER (WHERE w.contract_id IS NULL), 0) AS presales_fte
            FROM regions g
            JOIN countries c USING (region_code)
            JOIN people p USING (country_code)
            LEFT JOIN confirmed_work w
                   ON w.person_id = p.person_id AND %s BETWEEN w.start_date AND w.end_date
            GROUP BY g.region_code, g.name
            ORDER BY g.name
            """,
            (day,),
        ).fetchall()


def value_per_fte(conn: Connection, month: date, region_code: str | None = None) -> ValuePerFte:
    """Divide the month's prorated contract value by average confirmed FTE.

    Args:
        conn: Connection reading the monthly contract view and calendar.
        month: First day of the selected value month.
        region_code: Keep only the contracts of customers based in this region.

    Returns:
        The ratio, its inputs and a separate list of contracts without bookings.
        The ratio is None when no contract has confirmed staffing.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    days = weekdays(conn, month)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            """SELECT * FROM monthly_contracts
               WHERE month = %(month)s
                 AND (%(region)s::text IS NULL OR contract_id IN (
                     SELECT contract_id FROM contracts
                     JOIN customers USING (customer_id)
                     JOIN countries USING (country_code)
                     WHERE region_code = %(region)s))
               ORDER BY customer_name, contract_id""",
            {"month": month, "region": region_code},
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
                      sum(u.missing_fte) / %s AS fte
               FROM unfilled_demand u
               JOIN request_lines l USING (line_id)
               JOIN staffing_requests r USING (request_id)
               JOIN customers c USING (customer_id)
               WHERE u.day >= %s AND u.day < %s AND u.region_code IS NOT NULL AND u.missing_fte > 0
               GROUP BY u.region_code, r.request_id, r.title, c.name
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
                    region_code=code, name=name, fte=fte, drivers=drivers_by_region.get(code, [])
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


def unfilled_by(
    conn: Connection,
    month: date,
    group_by: Literal["customer", "skill"],
    region_code: str | None = None,
    limit: int = 10,
) -> list[tuple[str, Decimal]]:
    """Rank the customers or mandatory skills behind a month's unfilled demand.

    Args:
        conn: Connection reading demand and the reporting calendar.
        month: First day of the month.
        group_by: Group the lines by their customer or by each of their mandatory skills.
        region_code: Keep only the lines asked for in this region.
        limit: Largest number of rows to return.

    Returns:
        Labels with their unfilled FTE, largest first. Lines without a region are
        left out, as in the regional figures.

    Raises:
        HTTPException: 422 if the month has no weekdays in the reporting calendar.
    """
    return conn.execute(
        UNFILLED_BY[group_by],
        {
            "days": weekdays(conn, month),
            "start": month,
            "end": following_month(month),
            "region": region_code,
            "limit": limit,
        },
    ).fetchall()
