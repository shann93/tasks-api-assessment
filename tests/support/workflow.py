"""Prepare workflow states and verify transitions through the HTTP API."""

from collections.abc import Mapping, Sequence

from requests import Response

from .assertions import AssertionCollector, assert_graphql_success, validate_expected_fields, validate_task_structure
from .client import ApiClient
from .constants import TERMINAL_STATES, Identity, TaskEvent, TaskState
from .data import create_task
from .operations import TASK, TRANSITION_TASK


_PRESERVED_FIELDS = (
    "id", "tenantId", "name", "category", "priority", "createdBy", "assigneePool", "externalRefs", "createdAt",
)


def get_task_id(task: Mapping[str, object]) -> str:
    """Read the ID from a validated task response."""
    task_id = task["id"]
    assert isinstance(task_id, str)
    return task_id


def retrieve_task(client: ApiClient, caller: Identity, task_id: str) -> dict[str, object]:
    """Retrieve and validate the complete task for a known ID and tenant."""
    response = client.execute(TASK, token=caller.token, variables={"id": task_id})
    task = assert_graphql_success(response, "task")
    with AssertionCollector(f"Validate lookup of {task_id} by {caller.user_id}") as checks:
        validate_task_structure(checks, task)
        validate_expected_fields(checks, task, {"id": task_id, "tenantId": caller.tenant_id})
    return task


def transition_task(client: ApiClient, caller: Identity, task_id: str, event: TaskEvent) -> Response:
    """Send an event as the specified caller and return the raw response."""
    return client.execute(
        TRANSITION_TASK, token=caller.token, variables={"input": {"taskId": task_id, "event": event}},
    )


def compare_task_fields(
    checks: AssertionCollector,
    before: Mapping[str, object],
    after: Mapping[str, object],
    *,
    fields: Sequence[str] | None = None,
) -> None:
    """Compare selected fields, or the entire record, within a checkpoint."""
    if fields is None:
        checks.equal(set(after), set(before), field="task field names")
    expected = before if fields is None else {field: before[field] for field in fields}
    validate_expected_fields(checks, after, expected)


def _assert_persisted(
    client: ApiClient,
    reader: Identity,
    task: Mapping[str, object],
    step: str,
    *,
    fields: Sequence[str] | None = None,
) -> None:
    task_id = get_task_id(task)
    persisted = retrieve_task(client, reader, task_id)
    with AssertionCollector(f"Validate persisted {step} for {task_id}") as checks:
        compare_task_fields(checks, task, persisted, fields=fields)


def assert_task_unchanged(
    client: ApiClient,
    reader: Identity,
    before: Mapping[str, object],
    *,
    fields: Sequence[str] | None = None,
) -> None:
    """Read after a rejection and compare selected fields or the full record."""
    _assert_persisted(client, reader, before, "task after rejection", fields=fields)


def assert_transition_persisted(
    client: ApiClient,
    response: Response,
    *,
    reader: Identity,
    before: Mapping[str, object],
    expected_state: TaskState,
    expected_fields: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Check a successful event's result, unchanged fields, and subsequent lookup."""
    task_id = get_task_id(before)
    task = assert_graphql_success(response, "transitionTask")
    with AssertionCollector(f"Validate transition to {expected_state} for {task_id}") as checks:
        validate_task_structure(checks, task)
        validate_expected_fields(checks, task, {**(expected_fields or {}), "state": expected_state})
        compare_task_fields(checks, before, task, fields=_PRESERVED_FIELDS)
        if expected_state in TERMINAL_STATES:
            closed_at = task.get("closedAt")
            checks.check(
                isinstance(closed_at, str) and bool(closed_at.strip()),
                field="task.closedAt", expected="a populated timestamp", actual=closed_at,
            )
        else:
            validate_expected_fields(checks, task, {"closedAt": None})
    _assert_persisted(client, reader, task, f"transition to {expected_state}")
    return task


def prepare_task(
    client: ApiClient,
    creator: Identity,
    values: Mapping[str, object],
    *,
    state: TaskState = TaskState.OPEN,
    assignee: Identity | None = None,
) -> dict[str, object]:
    """Create a fresh task and verify the legal setup steps to reach `state`.

    Supply the pool in `values` and the claiming identity as `assignee` for
    progressed states. For Canceled, the creator cancels after an optional claim.
    """
    if assignee is None and state not in (TaskState.OPEN, TaskState.CANCELED):
        raise ValueError(f"Preparing {state} requires a claiming identity")

    task = create_task(client, creator, values)
    task_id = get_task_id(task)
    with AssertionCollector(f"Validate Open setup for {task_id}") as checks:
        validate_expected_fields(checks, task, {
            "state": TaskState.OPEN, "createdBy": creator.user_id, "closedAt": None,
        })
    _assert_persisted(client, creator, task, "creation")
    if state == TaskState.OPEN:
        return task

    if assignee is not None:
        response = transition_task(client, assignee, task_id, TaskEvent.CLAIM)
        task = assert_transition_persisted(
            client, response, reader=creator, before=task, expected_state=TaskState.IN_PROGRESS,
            expected_fields={"assignee": assignee.user_id},
        )
    if state == TaskState.CANCELED:
        response = transition_task(client, creator, task_id, TaskEvent.CANCEL)
        return assert_transition_persisted(client, response, reader=creator, before=task, expected_state=state)

    if state == TaskState.IN_PROGRESS:
        return task

    assert assignee is not None
    response = transition_task(client, assignee, task_id, TaskEvent.SUBMIT_FOR_REVIEW)
    task = assert_transition_persisted(
        client, response, reader=creator, before=task, expected_state=TaskState.IN_REVIEW,
    )
    if state == TaskState.IN_REVIEW:
        return task

    response = transition_task(client, assignee, task_id, TaskEvent.COMPLETE)
    return assert_transition_persisted(client, response, reader=creator, before=task, expected_state=TaskState.DONE)
