"""Verify task lifecycle transitions, persistence, and terminal behavior over HTTP."""

from collections.abc import Mapping
from datetime import datetime, timedelta

import pytest

from .support.assertions import AssertionCollector, assert_graphql_error, validate_expected_fields
from .support.client import ApiClient
from .support.constants import A_USER1, A_USER2, A_USER3, Category, ErrorCode, Identity, Priority, TaskEvent, TaskState
from .support.data import build_create_input, unique_external_ref
from .support.operations import CREATE_TASK
from .support.workflow import (
    assert_transition_persisted,
    compare_task_fields,
    get_task_id,
    prepare_task,
    retrieve_task,
    transition_task,
)


_INVALID_TRANSITIONS = (
    pytest.param(TaskState.OPEN, TaskEvent.SUBMIT_FOR_REVIEW, id="open-submit-for-review"),
    pytest.param(TaskState.OPEN, TaskEvent.COMPLETE, id="open-complete"),
    pytest.param(TaskState.IN_PROGRESS, TaskEvent.CLAIM, id="in-progress-claim"),
    pytest.param(TaskState.IN_PROGRESS, TaskEvent.COMPLETE, id="in-progress-complete"),
    pytest.param(TaskState.IN_REVIEW, TaskEvent.CLAIM, id="in-review-claim"),
    pytest.param(TaskState.IN_REVIEW, TaskEvent.SUBMIT_FOR_REVIEW, id="in-review-submit-for-review"),
    pytest.param(TaskState.DONE, TaskEvent.CLAIM, id="done-claim"),
    pytest.param(TaskState.DONE, TaskEvent.SUBMIT_FOR_REVIEW, id="done-submit-for-review"),
    pytest.param(TaskState.DONE, TaskEvent.COMPLETE, id="done-complete"),
    pytest.param(TaskState.DONE, TaskEvent.CANCEL, id="done-cancel"),
    pytest.param(TaskState.CANCELED, TaskEvent.CLAIM, id="canceled-claim"),
    pytest.param(TaskState.CANCELED, TaskEvent.SUBMIT_FOR_REVIEW, id="canceled-submit-for-review"),
    pytest.param(TaskState.CANCELED, TaskEvent.COMPLETE, id="canceled-complete"),
    pytest.param(TaskState.CANCELED, TaskEvent.CANCEL, id="canceled-cancel"),
)

_TERMINAL_STATES = (
    pytest.param(TaskState.DONE, id="done"),
    pytest.param(TaskState.CANCELED, id="canceled"),
)


@pytest.mark.parametrize(
    "verify_assignment",
    (
        pytest.param(False, id="contract"),
        pytest.param(True, marks=pytest.mark.assumption, id="initial-and-retained-assignee"),
    ),
)
def test_complete_lifecycle(api_client: ApiClient, verify_assignment: bool) -> None:
    """Claim, review, and complete, with optional assignment checks (A-003, A-005, A-024)."""
    values = build_create_input(
        category=Category.REQUEST,
        priority=Priority.HIGH,
        assigneePool=[A_USER2.user_id, A_USER3.user_id],
        externalRefs=[unique_external_ref("support"), unique_external_ref("issue-tracker")],
    )
    task = prepare_task(api_client, A_USER1, values)
    task_id = get_task_id(task)
    if verify_assignment:
        with AssertionCollector(f"Validate unassigned Open task {task_id}") as checks:
            validate_expected_fields(checks, task, {"assignee": None})

    for event, state in (
        (TaskEvent.CLAIM, TaskState.IN_PROGRESS),
        (TaskEvent.SUBMIT_FOR_REVIEW, TaskState.IN_REVIEW),
        (TaskEvent.COMPLETE, TaskState.DONE),
    ):
        expected = {"assignee": A_USER2.user_id} if event == TaskEvent.CLAIM or verify_assignment else None
        response = transition_task(api_client, A_USER2, task_id, event)
        task = assert_transition_persisted(
            api_client, response, reader=A_USER1, before=task, expected_state=state, expected_fields=expected,
        )


def test_empty_pool_can_be_claimed_by_another_tenant_member(api_client: ApiClient) -> None:
    """Allow a same-tenant user other than the creator to claim from an empty pool."""
    task = prepare_task(api_client, A_USER1, build_create_input(assigneePool=[]))
    response = transition_task(api_client, A_USER2, get_task_id(task), TaskEvent.CLAIM)
    assert_transition_persisted(
        api_client, response, reader=A_USER1, before=task, expected_state=TaskState.IN_PROGRESS,
        expected_fields={"assignee": A_USER2.user_id},
    )


@pytest.mark.parametrize(
    "start_state",
    (
        pytest.param(TaskState.OPEN, id="open"),
        pytest.param(TaskState.IN_PROGRESS, id="in-progress"),
        pytest.param(TaskState.IN_REVIEW, id="in-review"),
    ),
)
def test_creator_can_cancel_from_each_active_state(api_client: ApiClient, start_state: TaskState) -> None:
    """Allow cancellation by the creator, including when another user claimed the task."""
    values = build_create_input(assigneePool=[A_USER2.user_id])
    before = prepare_task(api_client, A_USER1, values, state=start_state, assignee=A_USER2)
    response = transition_task(api_client, A_USER1, get_task_id(before), TaskEvent.CANCEL)
    assert_transition_persisted(api_client, response, reader=A_USER1, before=before, expected_state=TaskState.CANCELED)


@pytest.mark.assumption
def test_cancel_retains_assignee(api_client: ApiClient) -> None:
    """Keep the existing assignee when the creator cancels a claimed task (A-024)."""
    values = build_create_input(assigneePool=[A_USER2.user_id])
    before = prepare_task(api_client, A_USER1, values, state=TaskState.IN_PROGRESS, assignee=A_USER2)
    response = transition_task(api_client, A_USER1, get_task_id(before), TaskEvent.CANCEL)
    assert_transition_persisted(
        api_client, response, reader=A_USER1, before=before, expected_state=TaskState.CANCELED,
        expected_fields={"assignee": A_USER2.user_id},
    )


@pytest.mark.parametrize("start_state,event", _INVALID_TRANSITIONS)
@pytest.mark.parametrize(
    "verify_entire_record",
    (
        pytest.param(False, id="conflict"),
        pytest.param(True, marks=pytest.mark.assumption, id="unchanged-record"),
    ),
)
def test_invalid_transition_is_rejected(
    api_client: ApiClient, start_state: TaskState, event: TaskEvent, verify_entire_record: bool,
) -> None:
    """Reject invalid events and optionally verify full record and timestamp stability (A-014, A-018)."""
    owner = A_USER1
    values = build_create_input(assigneePool=[owner.user_id], externalRefs=[unique_external_ref()])
    before = prepare_task(api_client, owner, values, state=start_state, assignee=owner)
    task_id = get_task_id(before)

    response = transition_task(api_client, owner, task_id, event)
    assert_graphql_error(response, ErrorCode.CONFLICT)
    after = retrieve_task(api_client, owner, task_id)
    with AssertionCollector(f"Validate {task_id} after rejected {event} from {start_state}") as checks:
        if verify_entire_record:
            compare_task_fields(checks, before, after)
        else:
            validate_expected_fields(checks, after, {"state": start_state})


def _utc_timestamp(checks: AssertionCollector, task: Mapping[str, object], field: str) -> datetime | None:
    """Parse a timestamp and report missing, invalid, or non-UTC values."""
    raw = checks.field(task, field, str, path="task")
    if raw is None:
        return None
    try:
        timestamp = datetime.fromisoformat(raw)
    except ValueError:
        checks.check(False, field=f"task.{field}", expected="an ISO 8601 datetime", actual=raw)
        return None
    offset = timestamp.utcoffset()
    checks.equal(offset, timedelta(0), field=f"task.{field} UTC offset")
    return timestamp if offset == timedelta(0) else None


@pytest.mark.assumption
@pytest.mark.parametrize(
    "terminal_caller,terminal_event,terminal_state",
    (
        pytest.param(A_USER2, TaskEvent.COMPLETE, TaskState.DONE, id="done"),
        pytest.param(A_USER1, TaskEvent.CANCEL, TaskState.CANCELED, id="canceled"),
    ),
)
def test_workflow_timestamps_are_utc_and_updates_do_not_go_backward(
    api_client: ApiClient, terminal_caller: Identity, terminal_event: TaskEvent, terminal_state: TaskState,
) -> None:
    """Use UTC timestamps, preserve creation time, and allow equal updates (A-002)."""
    task = prepare_task(api_client, A_USER1, build_create_input(assigneePool=[A_USER2.user_id]))
    task_id = get_task_id(task)
    created_at = task["createdAt"]
    with AssertionCollector(f"Validate timestamps on creation of {task_id}") as checks:
        _utc_timestamp(checks, task, "createdAt")
        previous_update = _utc_timestamp(checks, task, "updatedAt")

    for caller, event, state in (
        (A_USER2, TaskEvent.CLAIM, TaskState.IN_PROGRESS),
        (A_USER2, TaskEvent.SUBMIT_FOR_REVIEW, TaskState.IN_REVIEW),
        (terminal_caller, terminal_event, terminal_state),
    ):
        response = transition_task(api_client, caller, task_id, event)
        task = assert_transition_persisted(api_client, response, reader=A_USER1, before=task, expected_state=state)
        with AssertionCollector(f"Validate timestamps on {event} for {task_id}") as checks:
            validate_expected_fields(checks, task, {"createdAt": created_at})
            updated_at = _utc_timestamp(checks, task, "updatedAt")
            if updated_at is not None and previous_update is not None:
                checks.check(
                    updated_at >= previous_update, field="task.updatedAt",
                    expected=f"at or after {previous_update.isoformat()}", actual=task["updatedAt"],
                )
            if state == terminal_state:
                _utc_timestamp(checks, task, "closedAt")
        previous_update = updated_at


@pytest.mark.assumption
@pytest.mark.parametrize("terminal_state", _TERMINAL_STATES)
def test_terminal_close_time_equals_update_time(api_client: ApiClient, terminal_state: TaskState) -> None:
    """Record the same timestamp for the terminal update and closure (A-018)."""
    values = build_create_input(assigneePool=[A_USER2.user_id])
    task = prepare_task(api_client, A_USER1, values, state=terminal_state, assignee=A_USER2)
    with AssertionCollector(f"Validate closure time for {terminal_state} task {get_task_id(task)}") as checks:
        checks.equal(task["closedAt"], task["updatedAt"], field="task.closedAt vs updatedAt")


@pytest.mark.assumption
@pytest.mark.parametrize("terminal_state", _TERMINAL_STATES)
def test_terminal_task_keeps_external_reference_reserved(api_client: ApiClient, terminal_state: TaskState) -> None:
    """Reject reuse of an external reference held by a terminal task in the same tenant (A-010)."""
    reference = unique_external_ref()
    values = build_create_input(assigneePool=[A_USER2.user_id], externalRefs=[reference])
    task = prepare_task(api_client, A_USER1, values, state=terminal_state, assignee=A_USER2)
    task_id = get_task_id(task)

    duplicate = build_create_input(externalRefs=[reference])
    response = api_client.execute(CREATE_TASK, token=A_USER3.token, variables={"input": duplicate})
    assert_graphql_error(response, ErrorCode.CONFLICT)
    persisted = retrieve_task(api_client, A_USER1, task_id)
    with AssertionCollector(f"Validate external reference on {terminal_state} task {task_id}") as checks:
        validate_expected_fields(checks, persisted, {"state": terminal_state, "externalRefs": [reference]})
