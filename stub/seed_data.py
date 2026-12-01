"""Initialize independent stores from the assessment's eight seed tasks."""

from .models import Category, Priority, TaskState, TaskStore


def build_seed_store() -> TaskStore:
    """Initialize seed tasks with deterministic historical UTC timestamps.

    Unspecified timestamps use fixed ISO 8601 values with microsecond precision
    and a Z suffix. Creation times increase in assignment order; progressed
    tasks have later updates, with matching closure times for terminal states.
    Each call allocates fresh task dictionaries and nested lists without shared
    mutable seed data. The assignment documents are not read at runtime.

    Returns:
        An independent mutable store containing all eight assessment tasks.
    """
    return {
        "task-01": {
            "id": "task-01",
            "tenantId": "A",
            "name": "Fix login timeout",
            "category": Category.BUG,
            "priority": Priority.HIGH,
            "state": TaskState.OPEN,
            "createdBy": "a-admin",
            "assignee": None,
            "assigneePool": ["a-user1", "a-user2"],
            "externalRefs": [],
            "createdAt": "2024-01-01T00:00:00.000000Z",
            "updatedAt": "2024-01-01T00:00:00.000000Z",
            "closedAt": None,
        },
        "task-02": {
            "id": "task-02",
            "tenantId": "A",
            "name": "Update onboarding guide",
            "category": Category.REQUEST,
            "priority": Priority.MEDIUM,
            "state": TaskState.IN_PROGRESS,
            "createdBy": "a-admin",
            "assignee": "a-user1",
            "assigneePool": ["a-user1"],
            "externalRefs": [],
            "createdAt": "2024-01-02T00:00:00.000000Z",
            "updatedAt": "2024-01-02T01:00:00.000000Z",
            "closedAt": None,
        },
        "task-03": {
            "id": "task-03",
            "tenantId": "A",
            "name": "Review export format",
            "category": Category.REQUEST,
            "priority": Priority.LOW,
            "state": TaskState.IN_REVIEW,
            "createdBy": "a-admin",
            "assignee": "a-user1",
            "assigneePool": ["a-user1", "a-user2"],
            "externalRefs": [],
            "createdAt": "2024-01-03T00:00:00.000000Z",
            "updatedAt": "2024-01-03T01:00:00.000000Z",
            "closedAt": None,
        },
        "task-04": {
            "id": "task-04",
            "tenantId": "A",
            "name": "Resolve report crash",
            "category": Category.BUG,
            "priority": Priority.MEDIUM,
            "state": TaskState.DONE,
            "createdBy": "a-admin",
            "assignee": "a-user2",
            "assigneePool": ["a-user2"],
            "externalRefs": [],
            "createdAt": "2024-01-04T00:00:00.000000Z",
            "updatedAt": "2024-01-04T01:00:00.000000Z",
            "closedAt": "2024-01-04T01:00:00.000000Z",
        },
        "task-05": {
            "id": "task-05",
            "tenantId": "A",
            "name": "Add dark mode",
            "category": Category.REQUEST,
            "priority": Priority.LOW,
            "state": TaskState.CANCELED,
            "createdBy": "a-user1",
            "assignee": None,
            "assigneePool": [],
            "externalRefs": [],
            "createdAt": "2024-01-05T00:00:00.000000Z",
            "updatedAt": "2024-01-05T01:00:00.000000Z",
            "closedAt": "2024-01-05T01:00:00.000000Z",
        },
        "task-06": {
            "id": "task-06",
            "tenantId": "A",
            "name": "Triage new tickets",
            "category": Category.BUG,
            "priority": Priority.MEDIUM,
            "state": TaskState.OPEN,
            "createdBy": "a-admin",
            "assignee": None,
            "assigneePool": [],
            "externalRefs": [],
            "createdAt": "2024-01-06T00:00:00.000000Z",
            "updatedAt": "2024-01-06T00:00:00.000000Z",
            "closedAt": None,
        },
        "task-07": {
            "id": "task-07",
            "tenantId": "B",
            "name": "Tenant B task",
            "category": Category.BUG,
            "priority": Priority.HIGH,
            "state": TaskState.OPEN,
            "createdBy": "b-admin",
            "assignee": None,
            "assigneePool": [],
            "externalRefs": [],
            "createdAt": "2024-01-07T00:00:00.000000Z",
            "updatedAt": "2024-01-07T00:00:00.000000Z",
            "closedAt": None,
        },
        "task-08": {
            "id": "task-08",
            "tenantId": "A",
            "name": "Patch dependency",
            "category": Category.BUG,
            "priority": Priority.HIGH,
            "state": TaskState.OPEN,
            "createdBy": "a-admin",
            "assignee": None,
            "assigneePool": ["a-user1"],
            "externalRefs": [],
            "createdAt": "2024-01-08T00:00:00.000000Z",
            "updatedAt": "2024-01-08T00:00:00.000000Z",
            "closedAt": None,
        },
    }
