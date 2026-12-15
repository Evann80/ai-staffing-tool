"""Reference data for the demo identity switcher and request selectors."""

from fastapi import APIRouter
from psycopg.rows import dict_row

from app import access, customers, db
from app.api.identity import UserId
from app.api.schemas import (
    Contract,
    Country,
    Customer,
    Meta,
    NewContractIn,
    NewCustomerIn,
    Region,
    Skill,
    User,
)
from app.request_actions import require_customer

router = APIRouter(tags=["reference"])
ALL_ROLES = ("account_lead", "staffing_manager", "leadership")


@router.get("/meta")
def get_meta() -> Meta:
    """Give the application name and current reference date.

    Returns:
        Values shown in the header.
    """
    with db.connect() as conn:
        return Meta(app_name="Orchestral", today=access.today(conn))


@router.get("/users")
def list_users() -> list[User]:
    """List accounts for the demo selector without requiring a current user.

    Returns:
        Every account with its id, name and role.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT user_id, full_name, role FROM users ORDER BY user_id")
        return [User(**row) for row in cur]


@router.get("/regions")
def list_regions(user_id: UserId) -> list[Region]:
    """List the staffing regions.

    Args:
        user_id: Calling user, any role.

    Returns:
        Regions in alphabetical order.

    Raises:
        HTTPException: If the caller has no recognized demo account or role.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        access.require_role(conn, user_id, *ALL_ROLES)
        cur.execute("SELECT region_code, name FROM regions ORDER BY name")
        return [Region(**row) for row in cur]


@router.get("/countries")
def list_countries(user_id: UserId) -> list[Country]:
    """List countries available for customer registration.

    Args:
        user_id: Calling user, any role.

    Returns:
        Country codes and names sorted by name.

    Raises:
        HTTPException: If the caller has no recognized demo account or role.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        access.require_role(conn, user_id, *ALL_ROLES)
        cur.execute("SELECT country_code, name FROM countries ORDER BY name")
        return [Country(**row) for row in cur]


@router.get("/skills")
def list_skills(user_id: UserId) -> list[Skill]:
    """List the official skills a line can ask for.

    Args:
        user_id: Calling user, any role.

    Returns:
        Every skill with its category.

    Raises:
        HTTPException: If the caller has no recognized demo account or role.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        access.require_role(conn, user_id, *ALL_ROLES)
        cur.execute("SELECT skill_id, name, category FROM skills ORDER BY name")
        return [Skill(**row) for row in cur]


@router.get("/customers")
def list_customers(user_id: UserId) -> list[Customer]:
    """List customers visible to the caller.

    Args:
        user_id: Calling user. Account leads see only their own customers.

    Returns:
        Customers with country and region, sorted by name.

    Raises:
        HTTPException: If the caller has no recognized demo account or role.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        role = access.require_role(conn, user_id, *ALL_ROLES)
        cur.execute(
            """
            SELECT c.customer_id, c.name, c.industry, c.country_code, country.region_code
            FROM customers c JOIN countries country USING (country_code)
            WHERE %s <> 'account_lead' OR c.account_lead_id = %s
            ORDER BY c.name
            """,
            (role, user_id),
        )
        return [Customer(**row) for row in cur]


@router.post("/customers", status_code=201)
def create_customer(body: NewCustomerIn, user_id: UserId) -> Customer:
    """Create a customer owned by the current account lead.

    Args:
        body: Customer name, industry and country.
        user_id: Account lead adding the customer.

    Returns:
        The customer to select in the request form.

    Raises:
        HTTPException: If access is denied, the name is taken or the country is unknown.
    """
    with db.connect() as conn:
        return customers.create_customer(conn, user_id, body)


@router.get("/customers/{customer_id}/contracts")
def list_contracts(customer_id: int, user_id: UserId) -> list[Contract]:
    """List a customer's contracts for a delivery request.

    Args:
        customer_id: Customer to look up.
        user_id: Calling user. Account leads can only use their own customers.

    Returns:
        Contracts of the customer, most recent first.

    Raises:
        HTTPException: If the customer is missing or the caller cannot access it.
    """
    with db.connect() as conn, conn.cursor(row_factory=dict_row) as cur:
        role = access.require_role(conn, user_id, *ALL_ROLES)
        require_customer(conn, user_id, role, customer_id)
        cur.execute(
            """
            SELECT contract_id, name, value_eur, start_date, end_date
            FROM contracts WHERE customer_id = %s
            ORDER BY start_date DESC, contract_id DESC
            """,
            (customer_id,),
        )
        return [Contract(**row) for row in cur]


@router.post("/customers/{customer_id}/contracts", status_code=201)
def create_contract(customer_id: int, body: NewContractIn, user_id: UserId) -> Contract:
    """Create a delivery contract for a customer owned by the current account lead.

    Args:
        customer_id: Customer selected on the request.
        body: Contract name, value and dates.
        user_id: Account lead adding the contract.

    Returns:
        The contract to select in the request form.

    Raises:
        HTTPException: If access is denied, the dates are invalid or the contract exists.
    """
    with db.connect() as conn:
        return customers.create_contract(conn, user_id, customer_id, body)
