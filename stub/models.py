from dataclasses import dataclass
from enum import StrEnum
from typing import TypeAlias, TypedDict


class Category(StrEnum):
    BUG = "BUG"
    REQUEST = "REQUEST"


class Priority(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class TaskState(StrEnum):
    OPEN = "Open"
    IN_PROGRESS = "InProgress"
    IN_REVIEW = "InReview"
    DONE = "Done"
    CANCELED = "Canceled"


class TaskEvent(StrEnum):
    CLAIM = "CLAIM"
    SUBMIT_FOR_REVIEW = "SUBMIT_FOR_REVIEW"
    COMPLETE = "COMPLETE"
    CANCEL = "CANCEL"


class ExternalRef(TypedDict):
    system: str
    reference: str


class Task(TypedDict):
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
    ADMIN = "admin"
    USER = "user"


@dataclass(frozen=True)
class User:
    user_id: str
    tenant_id: str
    role: UserRole


class RequestContext(TypedDict):
    user: User
    store: TaskStore
