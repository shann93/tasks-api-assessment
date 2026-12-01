"""Define domain enums, task records, immutable identities, and request context."""

from dataclasses import dataclass
from enum import StrEnum
from typing import TypeAlias, TypedDict


class Category(StrEnum):
    """Task categories with their contract-defined serialized values."""

    BUG = "BUG"
    REQUEST = "REQUEST"


class Priority(StrEnum):
    """Task priority levels; MEDIUM is the schema's creation default."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class TaskState(StrEnum):
    """Workflow states preserving the contract's mixed-case values."""

    OPEN = "Open"
    IN_PROGRESS = "InProgress"
    IN_REVIEW = "InReview"
    DONE = "Done"
    CANCELED = "Canceled"


class TaskEvent(StrEnum):
    """Workflow event names accepted by the GraphQL schema."""

    CLAIM = "CLAIM"
    SUBMIT_FOR_REVIEW = "SUBMIT_FOR_REVIEW"
    COMPLETE = "COMPLETE"
    CANCEL = "CANCEL"


class ExternalRef(TypedDict):
    """A system/reference pair whose uniqueness is scoped to a tenant."""

    system: str
    reference: str


class Task(TypedDict):
    """A complete task record using GraphQL field names and UTC timestamp strings.

    Assignee is null when unassigned; closedAt is null outside terminal states. Nullable
    fields remain required dictionary keys even when their values are None.
    """

    id: str
    tenantId: str
    name: str
    category: Category
    priority: Priority
    state: TaskState
    createdBy: str
    assignee: str | None
    assigneePool: list[str]
    externalRefs: list[ExternalRef]
    createdAt: str
    updatedAt: str
    closedAt: str | None


TaskStore: TypeAlias = dict[str, Task]


class UserRole(StrEnum):
    """Roles attached to the fixed assessment identities."""

    ADMIN = "admin"
    USER = "user"


@dataclass(frozen=True)
class User:
    """An immutable caller identity carrying user, tenant, and role information."""

    user_id: str
    tenant_id: str
    role: UserRole


class RequestContext(TypedDict):
    """The authenticated caller and application-owned store passed to execution."""

    user: User
    store: TaskStore
