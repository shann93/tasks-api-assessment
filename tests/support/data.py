"""Seed expectations copied from the assessment and fresh creation inputs."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from .assertions import AssertionCollector, assert_graphql_success, validate_expected_fields, validate_task_structure
from .client import ApiClient
from .constants import A_ADMIN, A_USER1, A_USER2, B_ADMIN, Category, Identity, Priority, TaskState, Tenant
from .operations import CREATE_TASK


@dataclass(frozen=True)
class ExpectedSeedTask:
    """Fields supplied by the assignment for one seed record."""

    id: str
    tenant_id: Tenant
    name: str
    category: Category
    priority: Priority
    state: TaskState
    created_by: str
    assignee: str | None
    assignee_pool: tuple[str, ...]

    def expected_fields(self) -> dict[str, object]:
        """Convert assignment fields to a fresh GraphQL comparison mapping.

        Returns:
            Supplied field values, without invented timestamps or references.
        """
        return {
            "id": self.id,
            "tenantId": self.tenant_id,
            "name": self.name,
            "category": self.category,
            "priority": self.priority,
            "state": self.state,
            "createdBy": self.created_by,
            "assignee": self.assignee,
            "assigneePool": list(self.assignee_pool),
        }


# The assignment specifies ascending creation order in the order shown here.
SEED_TASKS = (
    ExpectedSeedTask("task-01", Tenant.A, "Fix login timeout", Category.BUG, Priority.HIGH,
                     TaskState.OPEN, A_ADMIN.user_id, None, (A_USER1.user_id, A_USER2.user_id)),
    ExpectedSeedTask("task-02", Tenant.A, "Update onboarding guide", Category.REQUEST, Priority.MEDIUM,
                     TaskState.IN_PROGRESS, A_ADMIN.user_id, A_USER1.user_id, (A_USER1.user_id,)),
    ExpectedSeedTask("task-03", Tenant.A, "Review export format", Category.REQUEST, Priority.LOW,
                     TaskState.IN_REVIEW, A_ADMIN.user_id, A_USER1.user_id, (A_USER1.user_id, A_USER2.user_id)),
    ExpectedSeedTask("task-04", Tenant.A, "Resolve report crash", Category.BUG, Priority.MEDIUM,
                     TaskState.DONE, A_ADMIN.user_id, A_USER2.user_id, (A_USER2.user_id,)),
    ExpectedSeedTask("task-05", Tenant.A, "Add dark mode", Category.REQUEST, Priority.LOW,
                     TaskState.CANCELED, A_USER1.user_id, None, ()),
    ExpectedSeedTask("task-06", Tenant.A, "Triage new tickets", Category.BUG, Priority.MEDIUM,
                     TaskState.OPEN, A_ADMIN.user_id, None, ()),
    ExpectedSeedTask("task-07", Tenant.B, "Tenant B task", Category.BUG, Priority.HIGH,
                     TaskState.OPEN, B_ADMIN.user_id, None, ()),
    ExpectedSeedTask("task-08", Tenant.A, "Patch dependency", Category.BUG, Priority.HIGH,
                     TaskState.OPEN, A_ADMIN.user_id, None, (A_USER1.user_id,)),
)
SEED_TASK_IDS = frozenset(seed.id for seed in SEED_TASKS)


def build_create_input(**overrides: object) -> dict[str, object]:
    """Build minimal creation input with a unique name and optional overrides.

    Args:
        **overrides: GraphQL fields to copy verbatim, including negative test values.

    Returns:
        A fresh input mapping with optional fields omitted unless supplied.
    """
    return {
        "name": f"Assessment task {uuid4().hex}",
        "category": Category.BUG,
        **deepcopy(overrides),
    }


def unique_external_ref(system: str = "assessment") -> dict[str, str]:
    """Generate a reference for a test-owned task.

    Args:
        system: The external system value to send.

    Returns:
        A fresh mapping with a unique reference value.
    """
    return {"system": system, "reference": uuid4().hex}


def create_task(
    client: ApiClient,
    caller: Identity,
    values: Mapping[str, object],
    *,
    expected_fields: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Submit explicit input and validate the response before returning the task.

    Args:
        client: The HTTP client for the service under test.
        caller: The authenticated creator and expected tenant.
        values: The input fields to send as supplied, preserving omissions.
        expected_fields: Independently known values. Defaults to the supplied
            input fields. The caller's tenant is always checked.

    Returns:
        The validated task record, including its assigned ID.

    Raises:
        AssertionError: The operation fails or the returned task is inconsistent.
    """
    expected = {**(values if expected_fields is None else expected_fields), "tenantId": caller.tenant_id}
    response = client.execute(CREATE_TASK, token=caller.token, variables={"input": dict(values)})
    task = assert_graphql_success(response, "createTask")
    with AssertionCollector(f"Validate creation by {caller.user_id}", context=f"input={dict(values)!r}") as checks:
        validate_task_structure(checks, task)
        validate_expected_fields(checks, task, expected)
        task_id = task.get("id")
        if isinstance(task_id, str):
            checks.check(bool(task_id), field="task.id", expected="a nonempty task ID", actual=task_id)
            checks.check(task_id not in SEED_TASK_IDS, field="task.id", expected="a non-seed ID", actual=task_id)
    return task


def create_collection_task(
    client: ApiClient,
    caller: Identity,
    *,
    category: Category = Category.BUG,
    priority: Priority = Priority.MEDIUM,
) -> tuple[str, dict[str, object]]:
    """Create a test-owned record and verify the response before using its ID.

    Args:
        client: The HTTP client for the service under test.
        caller: The authenticated owner of the new task.
        category: Category supplied in the creation input.
        priority: Priority supplied in the creation input.

    Returns:
        The assigned ID and independently known fields for later read assertions.

    Raises:
        AssertionError: Creation fails or the returned task is inconsistent.
    """
    values = build_create_input(category=category, priority=priority)
    expected = {**values, "tenantId": caller.tenant_id}
    task = create_task(client, caller, values)
    task_id = task["id"]
    assert isinstance(task_id, str)
    return task_id, expected
