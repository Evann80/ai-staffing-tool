"""Profile and weekly workload for a staffing manager."""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from app.access import require_role, today
from app.api.identity import UserId
from app.api.schemas import PersonDetail
from app.db import connect

router = APIRouter(tags=["people"])


@router.get("/people/{person_id}")
def get_person(
    person_id: int, user_id: UserId, start: date | None = None, end: date | None = None
) -> PersonDetail:
    """Read a person's profile and workload over an inclusive date range.

    Args:
        person_id: Person whose staffing history to inspect.
        user_id: Staffing manager viewing the profile.
        start: First day to include. Defaults to the application date.
        end: Last day to include. Defaults to 90 days after the start.

    Returns:
        Skills, overlapping leave and active assignments, plus average confirmed
        FTE for the selected weekdays of each week.

    Raises:
        HTTPException: If access is denied, the person is missing or the dates are invalid.
    """
    with connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        require_role(conn, user_id, "staffing_manager")
        start = start or today(conn)
        if not end and start.year == 9999:
            raise HTTPException(422, "Choose a date inside the staffing calendar.")
        end = end or start + timedelta(days=90)
        if end < start:
            raise HTTPException(422, "End date must follow the start date.")
        person = cur.execute(
            "SELECT p.*, region_code FROM people p JOIN countries USING(country_code)"
            " WHERE person_id=%s",
            (person_id,),
        ).fetchone()
        if not person:
            raise HTTPException(404, "Person not found.")
        skills = cur.execute(
            """SELECT skill_id,name,category,level FROM person_skills JOIN skills USING(skill_id)
               WHERE person_id=%s ORDER BY level DESC,name""",
            (person_id,),
        ).fetchall()
        leave = cur.execute(
            """SELECT start_date,end_date FROM time_off WHERE person_id=%s
               AND start_date<=%s AND end_date>=%s ORDER BY start_date""",
            (person_id, end, start),
        ).fetchall()
        assignments = cur.execute(
            """SELECT a.*,request_id,r.title AS request_title,l.label AS line_label
               FROM assignments a JOIN request_lines l USING(line_id)
               JOIN staffing_requests r USING(request_id)
               WHERE a.person_id=%s AND a.status<>'released'
                 AND a.start_date<=%s AND a.end_date>=%s ORDER BY a.start_date""",
            (person_id, end, start),
        ).fetchall()
        load = cur.execute(
            """SELECT date_trunc('week',day)::date AS week_start,
                      coalesce(sum(fte),0)/count(DISTINCT day) AS booked_fte
               FROM calendar LEFT JOIN confirmed_work w
                 ON person_id=%s AND day BETWEEN start_date AND end_date
               WHERE day BETWEEN %s AND %s AND is_weekday GROUP BY 1 ORDER BY 1""",
            (person_id, start, end),
        ).fetchall()
        return PersonDetail(
            **person, skills=skills, time_off=leave, assignments=assignments, load=load
        )
