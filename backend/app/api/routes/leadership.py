"""Leadership reporting from the confirmed plan, at an explicit date."""

from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app.access import require_role, today
from app.api.identity import UserId
from app.api.schemas import Kpis, PeopleStaffed, UnfilledDemand, UnstaffedContract, ValuePerFte
from app.db import connect

router = APIRouter(tags=["leadership"])


def following_month(day: date) -> date:
    """Return the first day of the next month, including across year boundaries."""
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def weekdays(conn: Connection, month: date) -> int:
    """Count weekdays in a calendar month, rejecting unsupported dates."""
    count = conn.execute(
        "SELECT count(*) FROM calendar WHERE is_weekday AND day >= %s AND day < %s",
        (month, following_month(month)),
    ).fetchone()[0]
    if not count:
        raise HTTPException(422, "Choose a month inside the demo calendar.")
    return count


def value_per_fte(conn: Connection, month: date) -> ValuePerFte:
    """Prorate staffed contracts and show unstaffed contracts separately."""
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
    """Divide missing FTE-days by the whole month's working volume."""
    days = weekdays(conn, month)
    with conn.cursor(row_factory=dict_row) as cur:
        regions = cur.execute(
            """SELECT region_code,name,coalesce(sum(missing_fte),0)/%s AS fte
               FROM regions LEFT JOIN
                 (SELECT * FROM unfilled_demand WHERE day >= %s AND day < %s) d USING(region_code)
               GROUP BY region_code,name ORDER BY fte DESC,name""",
            (days, month, following_month(month)),
        ).fetchall()
    missing = conn.execute(
        """SELECT count(*) FROM request_lines JOIN staffing_requests USING(request_id)
           WHERE status<>'cancelled' AND
                 (headcount IS NULL OR fte IS NULL OR start_date IS NULL OR end_date IS NULL)"""
    ).fetchone()[0]
    return UnfilledDemand(month=month, by_region=regions, lines_without_volume=missing)


@router.get("/kpis")
def get_kpis(user_id: UserId, as_of: date | None = None, month: date | None = None) -> Kpis:
    """Return current headcount, one month's contract value and next month's shortfall."""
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
