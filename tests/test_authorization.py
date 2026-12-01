"""Verify who may perform legal workflow events within a tenant."""

import pytest

from .support.assertions import AssertionCollector, assert_graphql_error, validate_expected_fields
from .support.client import ApiClient
from .support.constants import A_ADMIN, A_USER1, A_USER2, A_USER3, ErrorCode, Identity, TaskEvent, TaskState
from .support.data import build_create_input
from .support.workflow import (
    assert_task_unchanged,
    assert_transition_persisted,
    get_task_id,
    prepare_task,
    transition_task,
)


_WORKFLOW_FIELDS = ("state", "assignee", "closedAt")


def _prepare_authorization_task(
    api_client: ApiClient,
    creator: Identity,
    pool: tuple[Identity, ...],
    *,
    state: TaskState = TaskState.OPEN,
    assignee: Identity | None = None,
) -> dict[str, object]:
    """Check the persisted relationships that determine authorization."""
    pool_ids = [member.user_id for member in pool]
    task = prepare_task(api_client, creator, build_create_input(assigneePool=pool_ids), state=state, assignee=assignee)
    with AssertionCollector(f"Validate authorization prerequisites for {get_task_id(task)}") as checks:
        validate_expected_fields(checks, task, {
            "tenantId": creator.tenant_id, "createdBy": creator.user_id, "assigneePool": pool_ids, "state": state,
        })
        if assignee is not None:
            validate_expected_fields(checks, task, {"assignee": assignee.user_id})
    return task


@pytest.mark.parametrize(
    "caller,pool,allowed",
    (
        pytest.param(A_USER3, (A_USER2, A_USER3), True, id="second-pool-member"),
        pytest.param(A_USER1, (A_USER2, A_USER3), False, id="creator-outside-pool"),
        pytest.param(A_ADMIN, (A_USER2, A_USER3), False, id="admin-outside-pool"),
        pytest.param(A_ADMIN, (A_USER2, A_ADMIN), True, id="admin-in-pool"),
        pytest.param(A_ADMIN, (), True, id="admin-empty-pool"),
    ),
)
def test_claim_requires_pool_membership_when_pool_is_nonempty(
    api_client: ApiClient, caller: Identity, pool: tuple[Identity, ...], allowed: bool,
) -> None:
    """Apply the same pool rule to each member, the creator, and administrators."""
    before = _prepare_authorization_task(api_client, A_USER1, pool)
    response = transition_task(api_client, caller, get_task_id(before), TaskEvent.CLAIM)
    if allowed:
        assert_transition_persisted(
            api_client, response, reader=A_USER1, before=before, expected_state=TaskState.IN_PROGRESS,
            expected_fields={"assignee": caller.user_id},
        )
    else:
        assert_graphql_error(response, ErrorCode.FORBIDDEN)
        assert_task_unchanged(api_client, A_USER1, before, fields=_WORKFLOW_FIELDS)


@pytest.mark.parametrize(
    "start_state,event,destination",
    (
        pytest.param(TaskState.IN_PROGRESS, TaskEvent.SUBMIT_FOR_REVIEW, TaskState.IN_REVIEW, id="submit-for-review"),
        pytest.param(TaskState.IN_REVIEW, TaskEvent.COMPLETE, TaskState.DONE, id="complete"),
    ),
)
@pytest.mark.parametrize(
    "caller,assignee,pool,allowed",
    (
        pytest.param(A_USER3, A_USER2, (A_USER2, A_USER3), False, id="other-pool-member"),
        pytest.param(A_USER3, A_USER2, (A_USER2,), False, id="regular-user-outside-pool"),
        pytest.param(A_USER1, A_USER2, (A_USER2, A_USER3), False, id="creator-is-not-assignee"),
        pytest.param(A_ADMIN, A_USER2, (A_USER2, A_USER3), False, id="admin-is-not-assignee"),
        pytest.param(A_ADMIN, A_ADMIN, (A_USER2, A_ADMIN), True, id="admin-is-assignee"),
    ),
)
def test_review_and_completion_require_the_assignee(
    api_client: ApiClient, start_state: TaskState, event: TaskEvent, destination: TaskState,
    caller: Identity, assignee: Identity, pool: tuple[Identity, ...], allowed: bool,
) -> None:
    """Require the verified assignee for review and completion regardless of role."""
    before = _prepare_authorization_task(api_client, A_USER1, pool, state=start_state, assignee=assignee)
    response = transition_task(api_client, caller, get_task_id(before), event)
    if allowed:
        assert_transition_persisted(api_client, response, reader=A_USER1, before=before, expected_state=destination)
    else:
        assert_graphql_error(response, ErrorCode.FORBIDDEN)
        assert_task_unchanged(api_client, A_USER1, before, fields=_WORKFLOW_FIELDS)


@pytest.mark.parametrize(
    "start_state,caller,pool,allowed",
    (
        pytest.param(TaskState.OPEN, A_ADMIN, (A_USER2, A_USER3), True, id="open-unrelated-admin"),
        pytest.param(TaskState.IN_PROGRESS, A_ADMIN, (A_USER2, A_USER3), True, id="in-progress-unrelated-admin"),
        pytest.param(TaskState.IN_REVIEW, A_ADMIN, (A_USER2, A_USER3), True, id="in-review-unrelated-admin"),
        pytest.param(TaskState.OPEN, A_USER3, (A_USER2, A_USER3), False, id="open-pool-member"),
        pytest.param(TaskState.IN_REVIEW, A_USER3, (A_USER2, A_USER3), False, id="in-review-other-pool-member"),
        pytest.param(TaskState.OPEN, A_USER3, (A_USER2,), False, id="open-regular-user-outside-pool"),
        pytest.param(TaskState.IN_PROGRESS, A_USER3, (A_USER2,), False, id="in-progress-regular-user-outside-pool"),
        pytest.param(TaskState.IN_PROGRESS, A_USER2, (A_USER2,), False, id="in-progress-assignee"),
        pytest.param(TaskState.IN_REVIEW, A_USER2, (A_USER2,), False, id="in-review-assignee"),
    ),
)
def test_cancel_distinguishes_admins_from_regular_noncreators(
    api_client: ApiClient, start_state: TaskState, caller: Identity, pool: tuple[Identity, ...], allowed: bool,
) -> None:
    """Allow unrelated admins to cancel and deny regular noncreators in active states."""
    assignee = None if start_state == TaskState.OPEN else A_USER2
    before = _prepare_authorization_task(api_client, A_USER1, pool, state=start_state, assignee=assignee)
    if allowed:
        with AssertionCollector("Verify the canceling admin is neither creator nor assignee") as checks:
            for field in ("createdBy", "assignee"):
                checks.check(
                    before[field] != caller.user_id, field=f"task.{field}",
                    expected=f"a value other than {caller.user_id}", actual=before[field],
                )

    response = transition_task(api_client, caller, get_task_id(before), TaskEvent.CANCEL)
    if allowed:
        assert_transition_persisted(
            api_client, response, reader=A_USER1, before=before, expected_state=TaskState.CANCELED,
        )
    else:
        assert_graphql_error(response, ErrorCode.FORBIDDEN)
        assert_task_unchanged(api_client, A_USER1, before, fields=_WORKFLOW_FIELDS)


@pytest.mark.assumption
def test_forbidden_completion_preserves_the_entire_task(api_client: ApiClient) -> None:
    """Preserve the entire task after a nonassignee admin's attempt to complete it (A-014, A-018)."""
    before = _prepare_authorization_task(
        api_client, A_USER1, (A_USER2, A_ADMIN), state=TaskState.IN_REVIEW, assignee=A_USER2,
    )
    response = transition_task(api_client, A_ADMIN, get_task_id(before), TaskEvent.COMPLETE)
    assert_graphql_error(response, ErrorCode.FORBIDDEN)
    assert_task_unchanged(api_client, A_USER1, before)
