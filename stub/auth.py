from .models import User, UserRole


TOKEN_USERS: dict[str, User] = {
    "token-a-admin": User("a-admin", "A", UserRole.ADMIN),
    "token-a-user1": User("a-user1", "A", UserRole.USER),
    "token-a-user2": User("a-user2", "A", UserRole.USER),
    "token-a-user3": User("a-user3", "A", UserRole.USER),
    "token-b-admin": User("b-admin", "B", UserRole.ADMIN),
}


def authenticate(authorization: str | None) -> User | None:
    """Accept a Bearer scheme and exactly one known token."""
    if authorization is None:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return TOKEN_USERS.get(parts[1])
