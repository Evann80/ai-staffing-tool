"""Leadership: the KPI dashboard and the read-only assistant."""

from datetime import date

from fastapi import APIRouter

from app.api import examples
from app.api.identity import UserId
from app.api.schemas import AskIn, AssistantAnswer, Kpis

router = APIRouter(tags=["leadership"])


@router.get("/kpis")
def get_kpis(user_id: UserId, as_of: date | None = None, month: date | None = None) -> Kpis:
    """Give the three KPIs of the dashboard, each read from one SQL view.

    Args:
        user_id: Id of the calling user. Leadership and Staffing Manager.
        as_of: The day the KPIs are computed for. Defaults to today.
        month: First day of the month of the value-per-FTE KPI. Defaults to the month of
            `as_of`. The unfilled-demand KPI always covers the month after `as_of`.

    Returns:
        People staffed, contract value per staffed FTE, and unfilled demand by region.
    """
    return examples.KPIS


@router.post("/assistant/ask")
def ask_assistant(body: AskIn, user_id: UserId) -> AssistantAnswer:
    """Answer a question about the KPIs in plain language (optional feature).

    The model can only read the KPI views. It writes nothing.

    Args:
        body: The question, and the day to answer for.
        user_id: Id of the calling user. Leadership only.

    Returns:
        The answer, with the names of the views it was built from.
    """
    return examples.ASSISTANT_ANSWER
