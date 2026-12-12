"""Role and account boundaries for the local demo's user switcher."""

from datetime import date

from fastapi import HTTPException
from psycopg import Connection


def today(conn: Connection) -> date:
    """Read the application date for intake, availability and reporting.

    Args:
        conn: Open connection to the current dataset.

    Returns:
        The day pinned by an explicit --today, otherwise the server's current date.
    """
    pinned = conn.execute("SELECT today FROM demo_clock").fetchone()
    return pinned[0] if pinned else date.today()


def require_role(conn: Connection, user_id: int, *roles: str) -> str:
    """Check the selected demo user's role against the action's permissions.

    Args:
        conn: Connection to the demo user directory.
        user_id: Account selected in the role switcher.
        *roles: Allowed roles. Omit them to accept any known user.

    Returns:
        The role stored for this account.

    Raises:
        HTTPException: 401 for an unknown account or 403 for a disallowed role.
    """
    row = conn.execute("SELECT role FROM users WHERE user_id = %s", (user_id,)).fetchone()
    if not row:
        raise HTTPException(401, "Unknown demo user.")
    if roles and row[0] not in roles:
        raise HTTPException(403, "This action is unavailable for your role.")
    return row[0]


def request_role(conn: Connection, user_id: int, request_id: int, *roles: str) -> str:
    """Check the caller's role and restrict account leads to their own customers.

    Args:
        conn: Connection used to check the account and customer ownership.
        user_id: Account acting on the request.
        request_id: Request targeted by the action.
        *roles: Allowed roles, or all roles if omitted.

    Returns:
        The caller's role after both checks pass.

    Raises:
        HTTPException: 401 or 403 if the role check fails. A missing request and
            another lead's request both return 404 to avoid disclosing ownership.
    """
    role = require_role(conn, user_id, *roles)
    owner = conn.execute(
        """SELECT account_lead_id FROM staffing_requests JOIN customers USING (customer_id)
           WHERE request_id = %s""",
        (request_id,),
    ).fetchone()
    if not owner or (role == "account_lead" and user_id != owner[0]):
        raise HTTPException(404, "Request not found.")
    return role
