"""Verify createTask inputs, persistence, tenant isolation, and atomicity."""

from collections.abc import Mapping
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
from .support.constants import (
    A_ADMIN,
    A_USER1,
    A_USER2,
    A_USER3,
    B_ADMIN,
    DEFAULT_PRIORITY,
    MAX_NAME_LENGTH,
    MAX_PAGE_SIZE,
    MIN_NAME_LENGTH,
    Category,
    ErrorCode,
    Identity,
    Priority,
    TaskState,
)
from .support.data import build_create_input, create_task, unique_external_ref
from .support.operations import CREATE_TASK, TASK, TASK_FIELDS
from .support.pagination import TaskTraversal, walk_tasks


_DEFAULTED_FIELDS = (
    pytest.param("priority", "Priority", id="priority"),
    pytest.param("assigneePool", "[ID!]", id="assignee-pool"),
    pytest.param("externalRefs", "[ExternalRefInput!]", id="external-references"),
)


def _assert_persisted(
    client: ApiClient, caller: Identity, created: Mapping[str, object], expected: Mapping[str, object]
) -> None:
    """Read a created task and compare it with independent expectations and the create response.

    Args:
        client: HTTP client for the service under test.
        caller: Identity that created the task.
        created: Validated creation response, including the server-assigned ID.
        expected: Known fields from the inputs and scenario expectations.
    """
    task_id = created["id"]
    response = client.execute(TASK, token=caller.token, variables={"id": task_id})
    task = assert_graphql_success(response, "task")
    with AssertionCollector(f"Validate persisted task {task_id}") as checks:
        validate_task_structure(checks, task)
        validate_expected_fields(checks, task, {**expected, "tenantId": caller.tenant_id})
        checks.equal(task, created, field="task vs createTask")


def _assert_collection_unchanged(before: TaskTraversal, after: TaskTraversal) -> None:
    """Compare count, IDs, and all task fields after a rejected creation.

    Args:
        before: Complete HTTP snapshot taken before the rejected request.
        after: Complete HTTP snapshot taken after the rejected request.
    """
    old, new = before.records, after.records
    with AssertionCollector("Validate the collection after rejected creation") as checks:
        checks.equal(after.total_count, before.total_count, field="tasks.totalCount")
        checks.equal(set(new), set(old), field="task IDs")
        for task_id in sorted(old.keys() & new.keys()):
            checks.equal(new[task_id], old[task_id], field=f"tasks[{task_id}]")


def _defaulted_field_mutation(field: str, graphql_type: str) -> str:
    """Build the regression document for a nullable variable at a non-null input field.

    Args:
        field: Schema field with a default.
        graphql_type: Nullable GraphQL type for the variable.

    Returns:
        A mutation with the field supplied by a separate variable.
    """
    return f"""
    mutation CreateWithVariable($name: String!, $value: {graphql_type}) {{
        createTask(input: {{name: $name, category: BUG, {field}: $value}}) {{ {TASK_FIELDS} }}
    }}
    """


@pytest.mark.parametrize(
    ("caller", "category", "priority", "pool", "reference_count"),
    [
        pytest.param(A_ADMIN, Category.BUG, Priority.LOW, [], 0, id="a-admin-bug-low-empty-pool"),
        pytest.param(
            A_USER1, Category.REQUEST, Priority.HIGH, [A_USER2.user_id, A_USER3.user_id], 2,
            id="a-user-request-high-two-pool-members-and-references",
        ),
        pytest.param(
            B_ADMIN, Category.BUG, Priority.MEDIUM, [B_ADMIN.user_id], 1,
            id="b-admin-bug-medium-one-pool-member-and-reference",
        ),
    ],
)
def test_create_and_read_task_with_supplied_fields(
    api_client: ApiClient, caller: Identity, category: Category, priority: Priority, pool: list[str],
    reference_count: int,
) -> None:
    """Persist supplied category, priority, same-tenant pool members, and references."""
    values = build_create_input(
        category=category, priority=priority, assigneePool=pool,
        externalRefs=[unique_external_ref() for _ in range(reference_count)],
    )
    created = create_task(api_client, caller, values)
    _assert_persisted(api_client, caller, created, values)


def test_omitted_priority_defaults_to_medium(api_client: ApiClient) -> None:
    """Apply the contract's MEDIUM priority default when the field is omitted."""
    values = build_create_input(assigneePool=[], externalRefs=[])
    expected = {**values, "priority": DEFAULT_PRIORITY}
    created = create_task(api_client, A_ADMIN, values, expected_fields=expected)
    _assert_persisted(api_client, A_ADMIN, created, expected)


@pytest.mark.assumption
@pytest.mark.parametrize("caller", [A_ADMIN, A_USER1, B_ADMIN], ids=lambda caller: caller.user_id)
def test_minimal_creation_sets_owner_and_initial_fields(api_client: ApiClient, caller: Identity) -> None:
    """Set caller ownership, Open state, and empty optional fields for minimal input (A-003, A-005)."""
    values = build_create_input()
    expected = {
        **values, "priority": DEFAULT_PRIORITY, "createdBy": caller.user_id, "state": TaskState.OPEN,
        "assignee": None, "assigneePool": [], "externalRefs": [], "closedAt": None,
    }
    created = create_task(api_client, caller, values, expected_fields=expected)
    _assert_persisted(api_client, caller, created, expected)


@pytest.mark.assumption
def test_creation_timestamps_are_equal_and_use_iso_8601_utc(api_client: ApiClient) -> None:
    """Use equal, parseable UTC creation and update timestamps (A-002, A-018)."""
    values = build_create_input()
    created = create_task(api_client, A_ADMIN, values)
    with AssertionCollector("Validate timestamps on task creation") as checks:
        checks.equal(created["updatedAt"], created["createdAt"], field="task.updatedAt vs createdAt")
        for field in ("createdAt", "updatedAt"):
            raw = created[field]
            assert isinstance(raw, str)  # The creation helper checked the task shape.
            try:
                timestamp = datetime.fromisoformat(raw)
            except ValueError:
                checks.check(False, field=f"task.{field}", expected="an ISO 8601 datetime", actual=raw)
            else:
                checks.equal(timestamp.utcoffset(), timedelta(0), field=f"task.{field} UTC offset")


@pytest.mark.parametrize(
    ("name", "expected_name"),
    [
        pytest.param("x" * MIN_NAME_LENGTH, "x" * MIN_NAME_LENGTH, id="one-character"),
        pytest.param("x" * MAX_NAME_LENGTH, "x" * MAX_NAME_LENGTH, id="one-hundred-characters"),
        pytest.param("  Valid name\t", None, id="leading-and-trailing-whitespace"),
        pytest.param(f"  {'x' * MAX_NAME_LENGTH}\t", None, id="raw-over-limit-trimmed-at-limit"),
    ],
)
def test_valid_trimmed_name_length_is_accepted(
    api_client: ApiClient, name: str, expected_name: str | None
) -> None:
    """Accept names within the length bounds after trimming and verify persistence."""
    values = build_create_input(name=name)
    expected = {key: value for key, value in values.items() if key != "name"}
    if expected_name is not None:
        expected["name"] = expected_name
    created = create_task(api_client, A_ADMIN, values, expected_fields=expected)
    _assert_persisted(api_client, A_ADMIN, created, expected)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("", id="empty"),
        pytest.param(" \t\n ", id="whitespace-only"),
        pytest.param("x" * (MAX_NAME_LENGTH + 1), id="one-hundred-and-one"),
        pytest.param(f"  {'x' * (MAX_NAME_LENGTH + 1)}  ", id="still-over-limit-after-trimming"),
    ],
)
def test_invalid_trimmed_name_length_returns_bad_request(api_client: ApiClient, name: str) -> None:
    """Reject names whose trimmed length is zero or greater than 100."""
    values = build_create_input(name=name)
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("name", "stored_name"),
    [
        pytest.param("  Padded name\t", "Padded name", id="trim-surrounding-whitespace"),
        pytest.param(f"  {'x' * MAX_NAME_LENGTH}  ", "x" * MAX_NAME_LENGTH, id="store-trimmed-at-limit"),
        pytest.param("  Keep  internal\tspacing  ", "Keep  internal\tspacing", id="preserve-internal-whitespace"),
    ],
)
def test_create_persists_name_with_outer_whitespace_trimmed(
    api_client: ApiClient, name: str, stored_name: str
) -> None:
    """Store the trimmed name while preserving whitespace within it (A-011)."""
    values = build_create_input(name=name)
    expected = {**values, "name": stored_name}
    created = create_task(api_client, A_ADMIN, values, expected_fields=expected)
    _assert_persisted(api_client, A_ADMIN, created, expected)


@pytest.mark.parametrize("field", ["category", "priority"])
def test_invalid_enum_value_returns_bad_request(api_client: ApiClient, field: str) -> None:
    """Reject a category or priority outside the contract's enumerated values."""
    values = build_create_input(**{field: "UNRECOGNIZED"})
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize("field", ["name", "category"])
def test_missing_required_input_field_returns_bad_request(api_client: ApiClient, field: str) -> None:
    """Reject missing fields required by the inferred input schema (A-004, A-021)."""
    values = build_create_input()
    del values[field]
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("name", 42, id="numeric-name"),
        pytest.param("name", None, id="null-name"),
        pytest.param("category", None, id="null-category"),
        pytest.param("priority", None, id="null-priority"),
        pytest.param("assigneePool", None, id="null-assignee-pool"),
        pytest.param("externalRefs", None, id="null-external-references"),
    ],
)
def test_invalid_values_in_creation_input_object_return_bad_request(
    api_client: ApiClient, field: str, value: object
) -> None:
    """Reject mistyped or null input members (A-021, plus A-006 for null priority)."""
    values = build_create_input(**{field: value})
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("field", "value"), [("id", "client-task-id"), ("tenantId", B_ADMIN.tenant_id), ("createdBy", A_USER2.user_id)],
    ids=["task-id", "tenant", "creator"],
)
def test_creation_rejects_server_managed_input_field(api_client: ApiClient, field: str, value: str) -> None:
    """Reject server-managed fields in creation input (A-004, A-021)."""
    values = build_create_input(**{field: value})
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.parametrize(
    ("caller", "pool"),
    [
        pytest.param(A_ADMIN, ["unknown-user"], id="unknown-user"),
        pytest.param(A_ADMIN, [B_ADMIN.user_id], id="b-user-in-a-pool"),
        pytest.param(A_ADMIN, [A_USER1.user_id, "unknown-user"], id="valid-and-unknown-users"),
        pytest.param(B_ADMIN, [A_USER1.user_id], id="a-user-in-b-pool"),
    ],
)
def test_assignee_pool_with_invalid_member_returns_bad_request(
    api_client: ApiClient, caller: Identity, pool: list[str]
) -> None:
    """Reject the whole creation when any pool member is unknown or from another tenant."""
    values = build_create_input(assigneePool=pool)
    response = api_client.execute(CREATE_TASK, token=caller.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
def test_duplicate_assignee_pool_entries_are_preserved(api_client: ApiClient) -> None:
    """Preserve repeated valid pool members when creating a task (A-016)."""
    values = build_create_input(assigneePool=[A_USER1.user_id, A_USER1.user_id])
    created = create_task(api_client, A_ADMIN, values)
    _assert_persisted(api_client, A_ADMIN, created, values)


@pytest.mark.parametrize("caller", [A_ADMIN, A_USER1], ids=["same-user", "different-user"])
def test_external_reference_pair_cannot_be_reused_within_tenant(api_client: ApiClient, caller: Identity) -> None:
    """Enforce pair uniqueness for every creator within the tenant."""
    ref = unique_external_ref()
    original = build_create_input(externalRefs=[ref])
    created = create_task(api_client, A_ADMIN, original)
    duplicate = build_create_input(externalRefs=[ref])
    response = api_client.execute(CREATE_TASK, token=caller.token, variables={"input": duplicate})
    assert_graphql_error(response, ErrorCode.CONFLICT)
    _assert_persisted(api_client, A_ADMIN, created, original)


def test_external_reference_uniqueness_is_based_on_the_pair(api_client: ApiClient) -> None:
    """Allow pairs that share only a system or only a reference."""
    original = unique_external_ref()
    refs = (
        original, unique_external_ref(system=original["system"]),
        {**original, "system": f"alternate-{uuid4().hex}"},
    )
    created_tasks = []
    for ref in refs:
        values = build_create_input(externalRefs=[ref])
        created_tasks.append((create_task(api_client, A_ADMIN, values), values))
    for task, expected in created_tasks:
        _assert_persisted(api_client, A_ADMIN, task, expected)


def test_exact_reference_pair_can_be_reused_by_another_tenant(api_client: ApiClient) -> None:
    """Allow exact pair reuse across tenants while keeping both tasks tenant-local."""
    ref = unique_external_ref()
    input_a = build_create_input(externalRefs=[ref])
    input_b = build_create_input(externalRefs=[ref])
    task_a = create_task(api_client, A_ADMIN, input_a)
    task_b = create_task(api_client, B_ADMIN, input_b)
    _assert_persisted(api_client, A_ADMIN, task_a, input_a)
    _assert_persisted(api_client, B_ADMIN, task_b, input_b)
    for caller, foreign in ((A_ADMIN, task_b), (B_ADMIN, task_a)):
        response = api_client.execute(TASK, token=caller.token, variables={"id": foreign["id"]})
        assert_graphql_error(response, ErrorCode.NOT_FOUND)


@pytest.mark.assumption
def test_repeated_pair_in_one_creation_returns_conflict(api_client: ApiClient) -> None:
    """Reject duplicate pairs within the same creation request (A-013)."""
    ref = unique_external_ref()
    response = api_client.execute(
        CREATE_TASK, token=A_ADMIN.token, variables={"input": build_create_input(externalRefs=[ref, ref])}
    )
    assert_graphql_error(response, ErrorCode.CONFLICT)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("system", "", id="empty-system"),
        pytest.param("system", " \t ", id="whitespace-system"),
        pytest.param("reference", "", id="empty-reference"),
        pytest.param("reference", " \t ", id="whitespace-reference"),
    ],
)
def test_blank_external_reference_component_returns_bad_request(
    api_client: ApiClient, field: str, value: str
) -> None:
    """Require nonblank system and reference values (A-013)."""
    ref = {**unique_external_ref(), field: value}
    values = build_create_input(externalRefs=[ref])
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    "invalid_fields",
    [
        pytest.param({"name": ""}, id="invalid-name"),
        pytest.param({"assigneePool": [A_USER1.user_id, B_ADMIN.user_id]}, id="mixed-valid-and-foreign-pool"),
    ],
)
def test_invalid_creation_leaves_complete_collection_unchanged(
    api_client: ApiClient, invalid_fields: dict[str, object]
) -> None:
    """Leave all visible task records unchanged after invalid creation (A-014)."""
    before = walk_tasks(api_client, A_ADMIN, first=MAX_PAGE_SIZE)
    values = build_create_input(**invalid_fields)
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": values})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
    _assert_collection_unchanged(before, walk_tasks(api_client, A_ADMIN, first=MAX_PAGE_SIZE))


@pytest.mark.assumption
def test_conflicting_creation_neither_inserts_task_nor_reserves_unused_pair(api_client: ApiClient) -> None:
    """Preserve all records and keep an unused reference pair available after a conflict (A-014)."""
    reserved = unique_external_ref()
    unused = unique_external_ref()
    original = build_create_input(externalRefs=[reserved])
    created = create_task(api_client, A_ADMIN, original)
    before = walk_tasks(api_client, A_ADMIN, first=MAX_PAGE_SIZE)
    assert created["id"] in before.records, "The task reserving the pair must be in the baseline"
    conflicting = build_create_input(externalRefs=[unused, reserved])
    response = api_client.execute(CREATE_TASK, token=A_ADMIN.token, variables={"input": conflicting})
    assert_graphql_error(response, ErrorCode.CONFLICT)
    _assert_collection_unchanged(before, walk_tasks(api_client, A_ADMIN, first=MAX_PAGE_SIZE))

    reusable = build_create_input(externalRefs=[unused])
    reused = create_task(api_client, A_ADMIN, reusable)
    _assert_persisted(api_client, A_ADMIN, reused, reusable)
    _assert_persisted(api_client, A_ADMIN, created, original)


@pytest.mark.assumption
@pytest.mark.parametrize(("field", "graphql_type"), _DEFAULTED_FIELDS)
def test_null_nullable_variable_for_defaulted_creation_field_returns_bad_request(
    api_client: ApiClient, field: str, graphql_type: str
) -> None:
    """Reject explicit null during argument coercion (R-012, A-003, A-006, A-021)."""
    response = api_client.execute(
        _defaulted_field_mutation(field, graphql_type),
        token=A_ADMIN.token,
        variables={"name": build_create_input()["name"], "value": None},
    )
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(("field", "graphql_type"), _DEFAULTED_FIELDS)
def test_defaulted_creation_field_accepts_omitted_or_valid_nullable_variable(
    api_client: ApiClient, field: str, graphql_type: str
) -> None:
    """Apply defaults for omission and preserve valid supplied values (A-003, A-006, A-021)."""
    defaults = {"priority": DEFAULT_PRIORITY, "assigneePool": [], "externalRefs": []}
    valid = {"priority": Priority.HIGH, "assigneePool": [A_USER1.user_id], "externalRefs": [unique_external_ref()]}
    document = _defaulted_field_mutation(field, graphql_type)
    for variable, expected_value in (({}, defaults[field]), ({"value": valid[field]}, valid[field])):
        values = build_create_input()
        expected = {**values, field: expected_value}
        response = api_client.execute(document, token=A_ADMIN.token, variables={"name": values["name"], **variable})
        task = assert_graphql_success(response, "createTask")
        with AssertionCollector(f"Validate creation with {field} variable {variable!r}") as checks:
            validate_task_structure(checks, task)
            validate_expected_fields(checks, task, {**expected, "tenantId": A_ADMIN.tenant_id})
        _assert_persisted(api_client, A_ADMIN, task, expected)
