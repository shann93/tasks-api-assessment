"""Identify callers using the assessment's fixed tokens, without authorizing operations."""

from .models import User, UserRole


# Fixed identities supplied by the assessment, rather than a general user registry.
TOKEN_USERS: dict[str, User] = {
    "token-a-admin": User("a-admin", "A", UserRole.ADMIN),
    "token-a-user1": User("a-user1", "A", UserRole.USER),
    "token-a-user2": User("a-user2", "A", UserRole.USER),
    "token-a-user3": User("a-user3", "A", UserRole.USER),
    "token-b-admin": User("b-admin", "B", UserRole.ADMIN),
}


def authenticate(authorization: str | None) -> User | None:
    """Identify a caller from a Bearer header without business authorization.

    The endpoint calls this before parsing JSON. The scheme is case-insensitive;
    the token must match a fixed assessment token exactly.

    Args:
        authorization: The Authorization header, or None when absent.

    Returns:
        The matching user, or None for missing, malformed, or unknown credentials.
    """
    if authorization is None:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return TOKEN_USERS.get(parts[1])
