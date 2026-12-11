"""Who is calling: the user chosen in the "View as" selector.

The demo has no login. The front end sends the id of the chosen user in the `X-User-Id`
header, and the API decides from that user's role what they may read or do.
"""

from typing import Annotated

from fastapi import Depends, Header, HTTPException


def current_user_id(x_user_id: Annotated[int | None, Header()] = None) -> int:
    """Read the id of the calling user from the `X-User-Id` header.

    Args:
        x_user_id: Value of the header, filled in by FastAPI.

    Returns:
        The id of the user.

    Raises:
        HTTPException: 401 when the header is missing.
    """
    if x_user_id is None:
        raise HTTPException(status_code=401, detail="Send the X-User-Id header.")
    return x_user_id


# A route declares `user_id: UserId` to require the header. `Annotated[int, Depends(...)]`
# tells FastAPI to call `current_user_id` first and to pass its result to the route.
UserId = Annotated[int, Depends(current_user_id)]
