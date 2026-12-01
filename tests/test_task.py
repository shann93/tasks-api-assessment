"""Read-only task lookup checks using assignment seed expectations."""

from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from .support.assertions import (
    AssertionCollector,
    assert_graphql_error,
    assert_graphql_success,
    validate_expected_fields,
    validate_task_structure,
)
from .support.client import ApiClient
from .support.constants import A_ADMIN, A_USER1, A_USER2, A_USER3, B_ADMIN, ErrorCode, Identity, TaskState, Tenant
from .support.data import SEED_TASKS, ExpectedSeedTask
from .support.operations import TASK


TERMINAL_STATES = (TaskState.DONE, TaskState.CANCELED)


@pytest.mark.parametrize("seed", SEED_TASKS, ids=[seed.id for seed in SEED_TASKS])
def test_seed_task_matches_assignment(api_client: ApiClient, seed: ExpectedSeedTask) -> None:
    """Check the complete task shape and independently supplied seed values."""
    owner = A_ADMIN if seed.tenant_id == Tenant.A else B_ADMIN
    response = api_client.execute(TASK, token=owner.token, variables={"id": seed.id})
    task = assert_graphql_success(response, "task")

    with AssertionCollector(f"Validate seed task {seed.id}") as checks:
        validate_task_structure(checks, task)
        validate_expected_fields(checks, task, seed.expected_fields())
        if "closedAt" in task:
            closed_at = task["closedAt"]
            if seed.state in TERMINAL_STATES:
                checks.check(
                    isinstance(closed_at, str) and bool(closed_at.strip()),
                    field="task.closedAt",
                    expected="a populated closure timestamp",
                    actual=closed_at,
                )
            else:
                checks.equal(closed_at, None, field="task.closedAt")


@pytest.mark.assumption
@pytest.mark.parametrize("seed", SEED_TASKS, ids=[seed.id for seed in SEED_TASKS])
def test_seed_task_timestamps_use_iso_8601_utc(api_client: ApiClient, seed: ExpectedSeedTask) -> None:
    """A-002. Parse timestamps without requiring a specific precision or UTC suffix."""
    owner = A_ADMIN if seed.tenant_id == Tenant.A else B_ADMIN
    response = api_client.execute(TASK, token=owner.token, variables={"id": seed.id})
    task = assert_graphql_success(response, "task")
    fields = ("createdAt", "updatedAt")
    if seed.state in TERMINAL_STATES:
        fields += ("closedAt",)

    with AssertionCollector(f"Validate timestamps for {seed.id}") as checks:
        for field in fields:
            value = checks.field(task, field, str, path="task")
            if value is None:
                continue
            try:
                timestamp = datetime.fromisoformat(value)
            except ValueError:
                checks.check(False, field=f"task.{field}", expected="an ISO 8601 datetime", actual=value)
            else:
                checks.equal(timestamp.utcoffset(), timedelta(0), field=f"task.{field} UTC offset")


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("identity", "task_id"),
    [
        pytest.param(A_USER1, "task-05", id="creator"),
        pytest.param(A_USER1, "task-02", id="assignee"),
        pytest.param(A_USER2, "task-01", id="pool-member"),
        pytest.param(A_USER3, "task-01", id="outside-pool"),
    ],
)
def test_same_tenant_user_can_read_task(api_client: ApiClient, identity: Identity, task_id: str) -> None:
    """A-012. Allow reads across creator, assignment, and pool relationships."""
    response = api_client.execute(TASK, token=identity.token, variables={"id": task_id})
    task = assert_graphql_success(response, "task")

    with AssertionCollector(f"Validate lookup of {task_id} by {identity.user_id}") as checks:
        validate_expected_fields(checks, task, {"id": task_id, "tenantId": identity.tenant_id})


@pytest.mark.parametrize(
    ("identity", "task_id"),
    [
        pytest.param(A_ADMIN, None, id="unknown-task"),
        pytest.param(A_ADMIN, "task-07", id="a-admin-reads-b"),
        pytest.param(A_USER1, "task-07", id="a-user-reads-b"),
        pytest.param(B_ADMIN, "task-01", id="b-admin-reads-a"),
    ],
)
def test_unknown_or_foreign_task_returns_not_found(
    api_client: ApiClient, identity: Identity, task_id: str | None
) -> None:
    """Require the same status and error code for unknown and foreign task IDs."""
    requested_id = task_id if task_id is not None else str(uuid4())
    response = api_client.execute(TASK, token=identity.token, variables={"id": requested_id})
    assert_graphql_error(response, ErrorCode.NOT_FOUND)
