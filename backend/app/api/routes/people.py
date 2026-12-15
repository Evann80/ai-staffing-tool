"""Profile and weekly workload for a staffing manager."""

from datetime import date, timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException
from psycopg.rows import dict_row

from app import db, decisions, matching, suggestions
from app.access import require_role, today
from app.api.identity import UserId
from app.api.schemas import (
    ManualPreviewIn,
    ManualPreviewOut,
    ManualStageIn,
    PersonDetail,
    PersonFit,
    PersonRef,
    ProposePersonIn,
    RequestStatusChange,
)

router = APIRouter(tags=["people"])


@router.get("/people")
def list_people(user_id: UserId) -> list[PersonRef]:
    """Load names and cities for the on-demand person picker.

    Args:
        user_id: Staffing manager searching across all regions.

    Returns:
        Lightweight references in a stable order, including unranked people.

    Raises:
        HTTPException: If the user is not a staffing manager.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        require_role(conn, user_id, "staffing_manager")
        rows = cur.execute(
            "SELECT person_id, full_name, city FROM people ORDER BY full_name, person_id"
        )
        return [PersonRef.model_validate(row) for row in rows]


@router.get("/lines/{line_id}/people/{person_id}")
def check_person(
    line_id: int, person_id: int, user_id: UserId, include_remote: bool = False
) -> PersonFit:
    """Preview a person's fit and availability without changing the request.

    Args:
        line_id: Line to check over its entire period.
        person_id: Person selected by name.
        user_id: Staffing manager viewing the check.
        include_remote: Consider a person outside the requested region.

    Returns:
        Fit details and any reasons preventing a direct proposal.

    Raises:
        HTTPException: If access is denied, data is missing or demand is invalid.
    """
    with db.connect() as conn:
        require_role(conn, user_id, "staffing_manager")
        return matching.person_fit(conn, line_id, person_id, include_remote)


@router.post("/lines/{line_id}/people/{person_id}/propose")
def propose_person(
    tasks: BackgroundTasks, line_id: int, person_id: int, user_id: UserId, body: ProposePersonIn
) -> RequestStatusChange:
    """Propose a checked person for the full line, keeping any confirmed bookings until approval.

    Args:
        tasks: Refresh suggestions for outstanding needs after the proposal.
        line_id: Line requiring one person.
        person_id: Selected person.
        user_id: Staffing manager making the proposal.
        body: Reviewed version and remote preference.

    Returns:
        The request id and proposed status.

    Raises:
        HTTPException: If access is denied, the review is stale or the person cannot cover the line.
    """
    with db.connect() as conn:
        require_role(conn, user_id, "staffing_manager")
        result = decisions.propose_person(conn, line_id, person_id, user_id, body)
        suggestions.schedule(conn, tasks, result)
        return result


@router.post("/lines/{line_id}/manual-preview")
def preview_manual_team(
    line_id: int, user_id: UserId, body: ManualPreviewIn
) -> ManualPreviewOut:
    """Compute conflict-free slots, coverage and warnings for a manually chosen team.

    Args:
        line_id: Complete line to preview on.
        user_id: Staffing manager composing the team.
        body: Ordered people selected for the manual team.

    Returns:
        Computed schedule, per-person breakdown, projected coverage and warnings.

    Raises:
        HTTPException: If access is denied, data is missing or demand is invalid.
    """
    with db.connect() as conn:
        require_role(conn, user_id, "staffing_manager")
        return matching.manual_preview(conn, line_id, body.person_ids)


@router.post("/lines/{line_id}/manual-stage")
def stage_manual_team(
    tasks: BackgroundTasks, line_id: int, user_id: UserId, body: ManualStageIn
) -> RequestStatusChange:
    """Stage a reviewed manual team as a draft without reserving capacity yet.

    Args:
        tasks: Refresh previews for remaining unstaffed lines after staging.
        line_id: Complete line to stage the team on.
        user_id: Staffing manager staging the team.
        body: Reviewed request version, remote confirmation and assignment slots.

    Returns:
        The request id and proposed status.

    Raises:
        HTTPException: If access is denied, the review is stale, someone is below a
            mandatory skill level, capacity is exceeded
            or slot dates/FTE are invalid.
    """
    with db.connect() as conn:
        require_role(conn, user_id, "staffing_manager")
        result = decisions.stage_manual(conn, line_id, user_id, body)
        suggestions.schedule(conn, tasks, result)
        return result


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
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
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
