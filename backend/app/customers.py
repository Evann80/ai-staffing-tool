"""Save commercial details chosen by an account lead during request intake."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app import access
from app.api.schemas import Contract, Customer
from app.request_actions import require_customer


def create_contract(
    conn: Connection,
    user_id: int,
    customer_id: int,
    *,
    name: str,
    value_eur: Decimal,
    start_date: date,
    end_date: date,
) -> Contract:
    """Add a delivery contract in the caller's transaction.

    Args:
        conn: Open database connection.
        user_id: Account lead creating the contract.
        customer_id: Customer selected on the request.
        name: Commercial project name.
        value_eur: Total contract value in euros, including cents.
        start_date: First covered day.
        end_date: Last covered day, inclusive.

    Returns:
        The saved contract as shown in the request selector.

    Raises:
        HTTPException: If access is denied, details are invalid or the contract exists.
    """
    role = access.require_role(conn, user_id, "account_lead")
    require_customer(conn, user_id, role, customer_id)
    name = name.strip()
    if not name:
        raise HTTPException(422, "Enter a contract name.")
    if not 0 < value_eur < 10_000_000_000 or round(value_eur, 2) != value_eur:
        raise HTTPException(422, "Enter €0.01 to €9,999,999,999.99 with at most two decimals.")
    if end_date < start_date:
        raise HTTPException(422, "End date cannot be before start date.")
    first, last = conn.execute("SELECT min(day), max(day) FROM calendar").fetchone()
    if not first or start_date < first or end_date > last:
        raise HTTPException(422, f"Choose contract dates between {first} and {last}.")

    # Serialize saves for this customer so a double submission cannot insert two copies.
    conn.execute("SELECT 1 FROM customers WHERE customer_id = %s FOR UPDATE", (customer_id,))
    values = (customer_id, name, value_eur, start_date, end_date)
    if conn.execute(
        """SELECT 1 FROM contracts WHERE customer_id = %s AND name = %s
           AND value_eur = %s AND start_date = %s AND end_date = %s""",
        values,
    ).fetchone():
        raise HTTPException(409, "This contract already exists. Select it from the list.")
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            """INSERT INTO contracts (customer_id, name, value_eur, start_date, end_date)
               VALUES (%s, %s, %s, %s, %s)
               RETURNING contract_id, name, value_eur, start_date, end_date""",
            values,
        ).fetchone()
        return Contract(**row)


def create_customer(
    conn: Connection, user_id: int, *, name: str, industry: str, country_code: str
) -> Customer:
    """Assign a new customer to the account lead making the request.

    Args:
        conn: Open database connection.
        user_id: Caller selected in the demo account switcher.
        name: Customer's business name.
        industry: Industry supplied by the account lead.
        country_code: Country from the staffing directory.

    Returns:
        The saved customer with the region of its country.

    Raises:
        HTTPException: If the caller is not a lead or the details are invalid or duplicate.
    """
    access.require_role(conn, user_id, "account_lead")
    name, industry = name.strip(), industry.strip()
    if not name or not industry:
        raise HTTPException(422, "Enter a customer name and industry.")
    country = conn.execute(
        "SELECT region_code FROM countries WHERE country_code = %s", (country_code,)
    ).fetchone()
    if not country:
        raise HTTPException(422, "Choose a country from the list.")
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            """INSERT INTO customers (name, industry, country_code, account_lead_id)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (name) DO NOTHING
               RETURNING customer_id, name, industry, country_code""",
            (name, industry, country_code, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(409, "This customer name is already in use.")
        return Customer(**row, region_code=country[0])
