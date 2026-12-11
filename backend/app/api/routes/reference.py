"""Reference data: what the front end needs to fill its selectors."""

from fastapi import APIRouter

from app.api import examples
from app.api.identity import UserId
from app.api.schemas import Contract, Customer, Meta, Region, Skill, User

router = APIRouter(tags=["reference"])


@router.get("/meta")
def get_meta() -> Meta:
    """Give the name of the application and the fictional "today" of the dataset.

    Returns:
        The values the front end shows in its header.
    """
    return examples.META


@router.get("/users")
def list_users() -> list[User]:
    """List the application accounts, for the "View as" selector.

    Needs no `X-User-Id` header: it is how the front end learns which ids exist.

    Returns:
        Every account with its role.
    """
    return examples.USERS


@router.get("/regions")
def list_regions(user_id: UserId) -> list[Region]:
    """List the staffing regions.

    Args:
        user_id: Id of the calling user. Any role.

    Returns:
        The five regions.
    """
    return examples.REGIONS


@router.get("/skills")
def list_skills(user_id: UserId) -> list[Skill]:
    """List the official skills, the only ones a line can ask for.

    Args:
        user_id: Id of the calling user. Any role.

    Returns:
        Every skill with its category.
    """
    return examples.SKILLS


@router.get("/customers")
def list_customers(user_id: UserId) -> list[Customer]:
    """List the customers the user can create a request for.

    Args:
        user_id: Id of the calling user. An account lead gets their own customers, the
            other roles get all of them.

    Returns:
        The customers, sorted by name.
    """
    return examples.CUSTOMERS


@router.get("/customers/{customer_id}/contracts")
def list_contracts(customer_id: int, user_id: UserId) -> list[Contract]:
    """List the contracts of a customer, to tie a delivery request to one.

    Args:
        customer_id: Id of the customer.
        user_id: Id of the calling user. Any role.

    Returns:
        The contracts of the customer, most recent first.
    """
    return examples.CONTRACTS
