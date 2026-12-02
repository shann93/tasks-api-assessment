"""Public contract values maintained independently of the service."""

from dataclasses import dataclass, field
from enum import StrEnum


class Tenant(StrEnum):
    """Tenant identifiers in the assessment."""

    A = "A"
    B = "B"


class Role(StrEnum):
    """Roles of the assessment's authenticated identities."""

    ADMIN = "admin"
    USER = "user"


@dataclass(frozen=True)
class Identity:
    """A fixed assessment identity with its Bearer token."""

    token: str = field(repr=False)
    user_id: str
    tenant_id: Tenant
    role: Role


A_ADMIN = Identity("token-a-admin", "a-admin", Tenant.A, Role.ADMIN)
A_USER1 = Identity("token-a-user1", "a-user1", Tenant.A, Role.USER)
A_USER2 = Identity("token-a-user2", "a-user2", Tenant.A, Role.USER)
A_USER3 = Identity("token-a-user3", "a-user3", Tenant.A, Role.USER)
B_ADMIN = Identity("token-b-admin", "b-admin", Tenant.B, Role.ADMIN)


class Category(StrEnum):
    """Task categories specified by the contract."""

    BUG = "BUG"
    REQUEST = "REQUEST"


class Priority(StrEnum):
    """Task priorities specified by the contract."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class TaskState(StrEnum):
    """Workflow states with their public spelling."""

    OPEN = "Open"
    IN_PROGRESS = "InProgress"
    IN_REVIEW = "InReview"
    DONE = "Done"
    CANCELED = "Canceled"


TERMINAL_STATES = frozenset({TaskState.DONE, TaskState.CANCELED})


class TaskEvent(StrEnum):
    """Events accepted by the workflow contract."""

    CLAIM = "CLAIM"
    SUBMIT_FOR_REVIEW = "SUBMIT_FOR_REVIEW"
    COMPLETE = "COMPLETE"
    CANCEL = "CANCEL"


class ErrorCode(StrEnum):
    """Business and validation errors specified by the assessment."""

    BAD_REQUEST = "BAD_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    FORBIDDEN = "FORBIDDEN"
    CONFLICT = "CONFLICT"


MIN_NAME_LENGTH = 1
MAX_NAME_LENGTH = 100
MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 50
DEFAULT_PAGE_SIZE = 10
DEFAULT_PRIORITY = Priority.MEDIUM
