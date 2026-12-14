"""Leadership reporting from the confirmed plan, at an explicit date."""

from datetime import date

from fastapi import APIRouter, HTTPException

from app.access import require_role, today
from app.ai.leadership import ask_kpis
from app.api.identity import UserId
from app.api.schemas import Kpis, LeadershipAskIn, LeadershipAskOut
from app.db import connect
from app.kpis import demand, following_month, people_staffed, value_per_fte

router = APIRouter(tags=["leadership"])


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
        people = people_staffed(conn, day)
        if people is None:
            raise HTTPException(422, "Choose a date inside the demo calendar.")
        return Kpis(
            as_of=day,
            people_staffed=people,
            value_per_fte=value_per_fte(conn, (month or day).replace(day=1)),
            unfilled_demand=demand(conn, following_month(day)),
        )


@router.post("/kpis/ask")
def ask_about_kpis(body: LeadershipAskIn, user_id: UserId) -> LeadershipAskOut:
    """Answer a question about the KPIs with aggregated, read-only tools.

    Mistral chooses among five functions that read the same SQL views as the dashboard.
    No function returns a person, so a question about an individual gets a refusal.
    Nothing is stored: the front end resends the short conversation each time.

    Args:
        body: Period shown on the dashboard and the conversation, ending with the question.
        user_id: Leadership user or staffing manager.

    Returns:
        The answer, the tools called with their arguments and the model attribution.

    Raises:
        HTTPException: 403 for an account lead, 422 for a period outside the calendar or
            an invalid conversation, 503 without a Mistral key and 502 or 504 if the
            model fails. The dashboard does not depend on this endpoint.
    """
    with connect(snapshot=True) as conn:
        require_role(conn, user_id, "leadership", "staffing_manager")
        return ask_kpis(conn, body)
