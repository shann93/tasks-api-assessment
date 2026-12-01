"""Verify transition input, validation precedence, and tenant isolation."""

from collections.abc import Mapping
from http import HTTPStatus
from uuid import uuid4

import pytest

from .support.assertions import AssertionCollector, assert_graphql_error, validate_expected_fields
from .support.client import ApiClient
from .support.constants import A_ADMIN, A_USER1, A_USER2, A_USER3, B_ADMIN, ErrorCode, Identity, TaskEvent, TaskState
from .support.data import build_create_input
from .support.operations import TRANSITION_TASK
from .support.workflow import assert_task_unchanged, get_task_id, prepare_task, transition_task


_UNKNOWN_EVENT = "NOT_AN_EVENT"


@pytest.mark.assumption
@pytest.mark.parametrize(
    "variables",
    (
        pytest.param({"input": {"event": TaskEvent.CLAIM}}, id="missing-task-id"),
        pytest.param({"input": {"taskId": None, "event": TaskEvent.CLAIM}}, id="null-task-id"),
        pytest.param({"input": {"taskId": ["task-id"], "event": TaskEvent.CLAIM}}, id="list-task-id"),
        pytest.param({}, id="missing-input"),
        pytest.param({"input": None}, id="null-input"),
    ),
)
def test_invalid_transition_input_without_target_returns_bad_request(
    api_client: ApiClient, variables: Mapping[str, object],
) -> None:
    """Reject missing, null, or incorrectly typed input for the exposed schema (A-021)."""
    response = api_client.execute(TRANSITION_TASK, token=A_USER1.token, variables=variables)
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    "event_fields",
    (
        pytest.param({}, id="missing-event"),
        pytest.param({"event": None}, id="null-event"),
        pytest.param({"event": _UNKNOWN_EVENT}, id="unrecognized-event"),
    ),
)
def test_invalid_event_on_existing_task_returns_bad_request(
    api_client: ApiClient, event_fields: Mapping[str, object],
) -> None:
    """Reject invalid event input and preserve the existing target (A-021, A-014, A-018)."""
    before = prepare_task(api_client, A_USER1, build_create_input(assigneePool=[]))
    values = {"taskId": get_task_id(before), **event_fields}
    response = api_client.execute(TRANSITION_TASK, token=A_USER1.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
    assert_task_unchanged(api_client, A_USER1, before)


@pytest.mark.assumption
@pytest.mark.parametrize(
    "foreign_owner",
    (pytest.param(None, id="unknown-task"), pytest.param(B_ADMIN, id="foreign-task")),
)
def test_invalid_event_is_rejected_before_task_lookup(api_client: ApiClient, foreign_owner: Identity | None) -> None:
    """Return BAD_REQUEST for the invalid enum where a valid event returns NOT_FOUND (A-021)."""
    before = None
    if foreign_owner is None:
        task_id = f"missing-{uuid4().hex}"
    else:
        before = prepare_task(api_client, foreign_owner, build_create_input(assigneePool=[]))
        task_id = get_task_id(before)

    response = api_client.execute(
        TRANSITION_TASK, token=A_USER1.token, variables={"input": {"taskId": task_id, "event": _UNKNOWN_EVENT}},
    )
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
    if foreign_owner is not None and before is not None:
        assert_task_unchanged(api_client, foreign_owner, before)

    control = transition_task(api_client, A_USER1, task_id, TaskEvent.CLAIM)
    assert_graphql_error(control, ErrorCode.NOT_FOUND)
    if foreign_owner is not None and before is not None:
        assert_task_unchanged(api_client, foreign_owner, before)


@pytest.mark.assumption
def test_invalid_event_precedes_state_and_permission_checks(api_client: ApiClient) -> None:
    """Reject an invalid enum for an already claimed task targeted by an outsider (A-021, A-014, A-018)."""
    values = build_create_input(assigneePool=[A_USER2.user_id])
    before = prepare_task(api_client, A_USER1, values, state=TaskState.IN_PROGRESS, assignee=A_USER2)
    response = api_client.execute(
        TRANSITION_TASK, token=A_USER3.token,
        variables={"input": {"taskId": get_task_id(before), "event": _UNKNOWN_EVENT}},
    )
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
    assert_task_unchanged(api_client, A_USER1, before)


@pytest.mark.parametrize(
    "start_state,expected_code",
    (
        pytest.param(TaskState.OPEN, ErrorCode.FORBIDDEN, id="open-forbidden"),
        pytest.param(TaskState.IN_PROGRESS, ErrorCode.CONFLICT, id="in-progress-conflict"),
    ),
)
def test_claim_checks_state_before_caller_permission(
    api_client: ApiClient, start_state: TaskState, expected_code: ErrorCode,
) -> None:
    """Deny the same outsider by permission when Open and by state after a claim."""
    values = build_create_input(assigneePool=[A_USER2.user_id])
    before = prepare_task(api_client, A_USER1, values, state=start_state, assignee=A_USER2)
    response = transition_task(api_client, A_USER3, get_task_id(before), TaskEvent.CLAIM)
    assert_graphql_error(response, expected_code)
    fields = tuple(field for field in before if field != "updatedAt")
    assert_task_unchanged(api_client, A_USER1, before, fields=fields)


@pytest.mark.parametrize(
    "caller,owner",
    (
        pytest.param(A_USER3, B_ADMIN, id="a-user-to-b"),
        pytest.param(B_ADMIN, A_USER1, id="b-admin-to-a"),
    ),
)
@pytest.mark.parametrize(
    "event,start_state",
    (
        pytest.param(TaskEvent.CLAIM, TaskState.OPEN, id="claim-open"),
        pytest.param(TaskEvent.SUBMIT_FOR_REVIEW, TaskState.IN_PROGRESS, id="submit-in-progress"),
        pytest.param(TaskEvent.COMPLETE, TaskState.IN_REVIEW, id="complete-in-review"),
        pytest.param(TaskEvent.CANCEL, TaskState.OPEN, id="cancel-open"),
    ),
)
def test_foreign_task_is_indistinguishable_from_unknown_task(
    api_client: ApiClient, caller: Identity, owner: Identity, event: TaskEvent, start_state: TaskState,
) -> None:
    """Hide foreign tasks even when their state allows the requested event."""
    before = prepare_task(api_client, owner, build_create_input(assigneePool=[]), state=start_state, assignee=owner)
    if start_state != TaskState.OPEN:
        with AssertionCollector("Verify assignee before the cross-tenant attempt") as checks:
            validate_expected_fields(checks, before, {"assignee": owner.user_id})

    unknown = transition_task(api_client, caller, f"missing-{uuid4().hex}", event)
    assert_graphql_error(unknown, ErrorCode.NOT_FOUND)
    foreign = transition_task(api_client, caller, get_task_id(before), event)
    assert_graphql_error(foreign, ErrorCode.NOT_FOUND)
    assert_task_unchanged(api_client, owner, before)


@pytest.mark.parametrize(
    "caller,owner",
    (
        pytest.param(A_ADMIN, B_ADMIN, id="a-admin-to-b"),
        pytest.param(B_ADMIN, A_USER1, id="b-admin-to-a"),
    ),
)
def test_tenant_lookup_precedes_state_validation(api_client: ApiClient, caller: Identity, owner: Identity) -> None:
    """Return NOT_FOUND across tenants and CONFLICT to the owner for the same event and task."""
    before = prepare_task(
        api_client, owner, build_create_input(assigneePool=[]), state=TaskState.IN_PROGRESS, assignee=owner,
    )
    task_id = get_task_id(before)
    foreign = transition_task(api_client, caller, task_id, TaskEvent.CLAIM)
    assert_graphql_error(foreign, ErrorCode.NOT_FOUND)
    assert_task_unchanged(api_client, owner, before)

    owner_response = transition_task(api_client, owner, task_id, TaskEvent.CLAIM)
    assert_graphql_error(owner_response, ErrorCode.CONFLICT)
    assert_task_unchanged(api_client, owner, before, fields=("state", "assignee", "closedAt"))


@pytest.mark.parametrize(
    "token",
    (pytest.param(None, id="missing-token"), pytest.param("unknown-assessment-token", id="unknown-token")),
)
def test_transition_requires_authentication(api_client: ApiClient, token: str | None) -> None:
    """Reject a valid transition request without valid credentials and preserve the target."""
    before = prepare_task(api_client, A_USER1, build_create_input(assigneePool=[]))
    response = api_client.execute(
        TRANSITION_TASK, token=token,
        variables={"input": {"taskId": get_task_id(before), "event": TaskEvent.CLAIM}},
    )
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.text[:1000]
    assert_task_unchanged(api_client, A_USER1, before)
