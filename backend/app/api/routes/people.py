"""People: the drawer that opens when a name is clicked."""

from datetime import date

from fastapi import APIRouter

from app.api import examples
from app.api.identity import UserId
from app.api.schemas import PersonDetail

router = APIRouter(tags=["people"])


@router.get("/people/{person_id}")
def get_person(
    person_id: int, user_id: UserId, start: date | None = None, end: date | None = None
) -> PersonDetail:
    """Give the profile of a person, with their assignments and weekly load over a period.

    Args:
        person_id: Id of the person.
        user_id: Id of the calling user. Staffing Manager only.
        start: First day of the period. Defaults to today.
        end: Last day of the period. Defaults to three months after `start`.

    Returns:
        The biography, skills, time off, assignments and load per week.
    """
    return examples.PERSON_DETAIL
