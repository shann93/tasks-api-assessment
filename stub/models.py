from typing import Literal, TypeAlias, TypedDict


Category: TypeAlias = Literal["BUG", "REQUEST"]
Priority: TypeAlias = Literal["LOW", "MEDIUM", "HIGH"]
TaskState: TypeAlias = Literal["Open", "InProgress", "InReview", "Done", "Canceled"]
TaskEvent: TypeAlias = Literal["CLAIM", "SUBMIT_FOR_REVIEW", "COMPLETE", "CANCEL"]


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
