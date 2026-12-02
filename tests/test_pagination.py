"""Verify task pagination, cursor boundaries, and tenant isolation."""

from datetime import datetime
from uuid import uuid4

import pytest

from .support.assertions import AssertionCollector, assert_graphql_error, parse_utc_timestamp, validate_expected_fields
from .support.client import ApiClient
from .support.constants import (
    A_ADMIN,
    A_USER3,
    B_ADMIN,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    MIN_PAGE_SIZE,
    ErrorCode,
    Identity,
    TaskState,
    Tenant,
)
from .support.data import SEED_TASK_IDS, SEED_TASKS, create_collection_task
from .support.operations import TASKS
from .support.pagination import TaskTraversal, fetch_task_page, walk_tasks


def _check_seed_records(checks: AssertionCollector, result: TaskTraversal, tenant: Tenant) -> None:
    """Check seed membership, relative order, and fields against the assignment."""
    expected = [seed for seed in SEED_TASKS if seed.tenant_id == tenant]
    records = result.records
    checks.equal(
        [task_id for task_id in records if task_id in SEED_TASK_IDS],
        [seed.id for seed in expected],
        field=f"tenant {tenant} seed IDs in creation order",
    )
    for seed in expected:
        if seed.id in records:
            validate_expected_fields(checks, records[seed.id], seed.expected_fields(), path=f"tasks[{seed.id}]")


def _create_batch(
    client: ApiClient, caller: Identity, baseline: TaskTraversal, count: int
) -> dict[str, dict[str, object]]:
    """Create a batch with valid fresh IDs and record the fields supplied in setup."""
    existing = baseline.records
    expected: dict[str, dict[str, object]] = {}
    for _ in range(count):
        task_id, fields = create_collection_task(client, caller)
        assert task_id not in existing and task_id not in expected, f"Creation reused task ID {task_id!r}"
        expected[task_id] = fields
    return expected


def _check_additions(
    checks: AssertionCollector,
    baseline: TaskTraversal,
    additions: dict[str, dict[str, object]],
    result: TaskTraversal,
) -> None:
    """Verify the exact ID and count delta, the inputs, and preservation of old records."""
    old = baseline.records
    current = result.records
    checks.equal(set(current), set(old) | additions.keys(), field="complete task IDs")
    checks.equal(result.total_count, baseline.total_count + len(additions), field="tasks.totalCount")
    for task_id in old.keys() & current.keys():
        checks.equal(current[task_id], old[task_id], field=f"tasks[{task_id}] before creation")
    for task_id, expected in additions.items():
        if task_id in current:
            validate_expected_fields(checks, current[task_id], expected, path=f"tasks[{task_id}]")


def _check_creation_order(checks: AssertionCollector, result: TaskTraversal) -> None:
    """Check ascending UTC instants across page boundaries, allowing ties."""
    previous: tuple[str, datetime] | None = None
    for task_id, task in result.records.items():
        path = f"tasks[{task_id}]"
        created = parse_utc_timestamp(checks, task, "createdAt", path=path)
        if created is None:
            continue
        if previous is not None:
            prior_id, prior = previous
            checks.check(
                prior <= created, field=f"{path}.createdAt",
                expected=f"at or after tasks[{prior_id}].createdAt ({prior.isoformat()})", actual=task["createdAt"],
            )
        previous = (task_id, created)


def test_two_record_pages_include_baseline_and_five_new_tasks(api_client: ApiClient) -> None:
    """Compare a complete two-record walk with a baseline and five controlled creations."""
    baseline = walk_tasks(api_client, A_ADMIN, first=7)
    with AssertionCollector("Verify assignment seeds before creating tasks") as checks:
        _check_seed_records(checks, baseline, Tenant.A)

    additions = _create_batch(api_client, A_ADMIN, baseline, count=5)
    result = walk_tasks(api_client, A_ADMIN, first=2)
    with AssertionCollector("Verify the complete collection after five creations") as checks:
        _check_additions(checks, baseline, additions, result)
        _check_seed_records(checks, result, Tenant.A)


@pytest.mark.assumption
def test_created_at_is_ascending_across_pages(api_client: ApiClient) -> None:
    """A-002. Compare parsed UTC instants across pages and allow equal timestamps."""
    task_id, expected = create_collection_task(api_client, A_ADMIN)
    result = walk_tasks(api_client, A_ADMIN, first=2)
    records = result.records
    with AssertionCollector("Validate creation order across the collection") as checks:
        checks.check(task_id in records, field="new task ID", expected=f"{task_id!r} in the collection", actual=list(records))
        if task_id in records:
            validate_expected_fields(checks, records[task_id], expected, path=f"tasks[{task_id}]")
        _check_creation_order(checks, result)


def test_minimum_page_size_can_walk_complete_collection(api_client: ApiClient) -> None:
    """Walk the unchanged tenant collection with one record per request."""
    baseline = walk_tasks(api_client, A_ADMIN, first=7)
    result = walk_tasks(api_client, A_ADMIN, first=MIN_PAGE_SIZE)
    with AssertionCollector("Validate the one-record page traversal") as checks:
        _check_seed_records(checks, result, Tenant.A)
        checks.equal(result.records, baseline.records, field="complete task records")
        checks.equal(result.total_count, baseline.total_count, field="tasks.totalCount")


@pytest.mark.assumption
def test_default_and_maximum_page_sizes_with_enough_tasks(api_client: ApiClient) -> None:
    """Walk full default and maximum pages in creation order (A-001, A-002)."""
    baseline = walk_tasks(api_client, A_ADMIN, first=17)
    with AssertionCollector("Verify assignment seeds before page-size setup") as checks:
        _check_seed_records(checks, baseline, Tenant.A)
    additions = _create_batch(
        api_client, A_ADMIN, baseline, count=max(0, MAX_PAGE_SIZE + 1 - baseline.total_count)
    )
    omitted = walk_tasks(api_client, A_ADMIN)
    explicit = walk_tasks(api_client, A_ADMIN, first=DEFAULT_PAGE_SIZE)
    maximum = walk_tasks(api_client, A_ADMIN, first=MAX_PAGE_SIZE)
    for label, size, result in (
        ("omitted", DEFAULT_PAGE_SIZE, omitted),
        (str(DEFAULT_PAGE_SIZE), DEFAULT_PAGE_SIZE, explicit),
        (str(MAX_PAGE_SIZE), MAX_PAGE_SIZE, maximum),
    ):
        first_page = result.pages[0]
        with AssertionCollector(f"Validate traversal with first={label}") as checks:
            _check_additions(checks, baseline, additions, result)
            _check_seed_records(checks, result, Tenant.A)
            _check_creation_order(checks, result)
            checks.equal(len(first_page.edges), size, field="first page size")
            checks.equal(first_page.has_next_page, True, field="first page hasNextPage")
    with AssertionCollector("Compare omitted and explicit default traversal") as checks:
        checks.equal(omitted.records, explicit.records, field="complete task records")


def test_omitted_first_matches_explicit_default(api_client: ApiClient) -> None:
    """Compare the default traversal with explicit first=10 while allowing sparse pages."""
    baseline = walk_tasks(api_client, A_ADMIN)
    explicit = walk_tasks(api_client, A_ADMIN, first=DEFAULT_PAGE_SIZE)
    with AssertionCollector("Compare omitted first with explicit first=10") as checks:
        _check_seed_records(checks, baseline, Tenant.A)
        checks.equal(explicit.total_count, baseline.total_count, field="tasks.totalCount")
        checks.equal(len(explicit.pages[0].edges), len(baseline.pages[0].edges), field="first page size")
        checks.equal(explicit.records, baseline.records, field="complete task records")


@pytest.mark.parametrize(
    "first",
    [
        pytest.param(0, id="zero"),
        pytest.param(-1, id="negative"),
        pytest.param(MAX_PAGE_SIZE + 1, id="above-maximum"),
        pytest.param(1.5, id="fractional", marks=pytest.mark.assumption),
    ],
)
def test_invalid_page_size_returns_bad_request(api_client: ApiClient, first: int | float) -> None:
    """Reject values outside 1–50. The fractional input uses the inferred Int type under A-021."""
    response = api_client.execute(TASKS, token=A_ADMIN.token, variables={"first": first})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


def test_exactly_full_final_page_has_no_next_page(api_client: ApiClient) -> None:
    """Use the continuation from the penultimate one-record page to verify the final page."""
    baseline = walk_tasks(api_client, A_ADMIN, first=MIN_PAGE_SIZE)
    assert len(baseline.pages) >= 2, "Need a final page and a preceding continuation cursor"
    cursor = baseline.pages[-2].end_cursor
    assert cursor is not None
    page = fetch_task_page(api_client, A_ADMIN, {"first": MIN_PAGE_SIZE, "after": cursor})
    with AssertionCollector("Validate exactly full final page") as checks:
        checks.equal(page.ids, list(baseline.records)[-1:], field="final task IDs")
        checks.equal(page.total_count, baseline.total_count, field="tasks.totalCount")
        checks.equal(page.has_next_page, False, field="tasks.pageInfo.hasNextPage")


@pytest.mark.assumption
def test_after_final_cursor_returns_empty_page(api_client: ApiClient) -> None:
    """A-009. The cursor on the last record can be used for an empty next page."""
    baseline = walk_tasks(api_client, A_ADMIN, first=7)
    cursor = baseline.pages[-1].end_cursor
    assert cursor is not None, "Expected an endCursor on the final nonempty page"
    page = fetch_task_page(api_client, A_ADMIN, {"first": 2, "after": cursor})
    with AssertionCollector("Validate continuation after the final cursor") as checks:
        checks.equal(page.ids, [], field="tasks.edges task IDs")
        checks.equal(page.total_count, baseline.total_count, field="tasks.totalCount")
        checks.equal(page.has_next_page, False, field="tasks.pageInfo.hasNextPage")


@pytest.mark.assumption
def test_empty_page_end_cursor_is_null(api_client: ApiClient) -> None:
    """A-007. An empty page has a null endCursor. A-009 supplies the empty page."""
    baseline = walk_tasks(api_client, A_ADMIN, first=7)
    cursor = baseline.pages[-1].end_cursor
    assert cursor is not None, "Expected an endCursor on the final nonempty page"
    page = fetch_task_page(api_client, A_ADMIN, {"first": 2, "after": cursor})
    assert not page.edges, "Expected an empty page after the final cursor"
    assert page.end_cursor is None


@pytest.mark.assumption
def test_nonfinal_pages_fill_requested_size(api_client: ApiClient) -> None:
    """A-001. Only the final page may have fewer records than requested."""
    size = 2
    result = walk_tasks(api_client, A_ADMIN, first=size)
    assert len(result.pages) > 1, "Expected multiple pages for the tenant A seeds"
    with AssertionCollector("Validate sizes of nonfinal pages") as checks:
        for index, page in enumerate(result.pages[:-1], start=1):
            checks.equal(len(page.edges), size, field=f"tasks page {index} edge count")


@pytest.mark.assumption
@pytest.mark.parametrize("empty", [pytest.param(True, id="empty"), pytest.param(False, id="unrecognized")])
def test_invalid_cursor_returns_bad_request(api_client: ApiClient, empty: bool) -> None:
    """A-009. Reject an empty or unrecognized cursor with an otherwise valid request."""
    after = "" if empty else f"unrecognized-{uuid4()}"
    response = api_client.execute(TASKS, token=A_ADMIN.token, variables={"first": 2, "after": after})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("owner", "caller"),
    [pytest.param(A_ADMIN, B_ADMIN, id="a-cursor-in-b"), pytest.param(B_ADMIN, A_ADMIN, id="b-cursor-in-a")],
)
def test_cursor_from_another_tenant_is_invalid(api_client: ApiClient, owner: Identity, caller: Identity) -> None:
    """A-009. Reject an API-issued cursor belonging to a different tenant."""
    first_page = fetch_task_page(api_client, owner, {"first": 1})
    if not first_page.has_next_page:
        create_collection_task(api_client, owner)
        first_page = fetch_task_page(api_client, owner, {"first": 1})
    cursor = first_page.end_cursor
    assert first_page.has_next_page and cursor is not None, f"Need a continuation from tenant {owner.tenant_id}"
    response = api_client.execute(TASKS, token=caller.token, variables={"first": 1, "after": cursor})
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
def test_cursor_outside_current_filter_is_invalid(api_client: ApiClient) -> None:
    """A-008 and A-009. Use a continuation from an Open page with a Done filter."""
    page = fetch_task_page(api_client, A_ADMIN, {"first": 1, "filter": {"state": TaskState.OPEN}})
    assert page.edges and page.edges[-1]["node"]["state"] == TaskState.OPEN, "Need an Open task"
    assert page.has_next_page and page.end_cursor is not None, "Need a continuation for the Open task"
    response = api_client.execute(
        TASKS,
        token=A_ADMIN.token,
        variables={"first": 2, "after": page.end_cursor, "filter": {"state": TaskState.DONE}},
    )
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
def test_null_after_starts_at_same_page_as_omitted_after(api_client: ApiClient) -> None:
    """A-009. Omitting after and supplying null both start at the first page."""
    omitted = fetch_task_page(api_client, A_ADMIN, {"first": 2})
    explicit = fetch_task_page(api_client, A_ADMIN, {"first": 2, "after": None})
    assert omitted.edges, "Expected a nonempty first page for tenant A"
    with AssertionCollector("Compare null and omitted after") as checks:
        checks.equal(explicit.ids, omitted.ids, field="first page task IDs")
        checks.equal(explicit.total_count, omitted.total_count, field="tasks.totalCount")
        checks.equal(explicit.has_next_page, omitted.has_next_page, field="tasks.pageInfo.hasNextPage")


@pytest.mark.parametrize(
    "caller",
    [
        pytest.param(A_ADMIN, id="a-admin"),
        pytest.param(B_ADMIN, id="b-admin"),
        pytest.param(A_USER3, id="a-regular-user", marks=pytest.mark.assumption),
    ],
)
def test_collection_contains_only_callers_tenant(api_client: ApiClient, caller: Identity) -> None:
    """Verify tenant isolation. The regular user sees all tenant seeds under A-012."""
    result = walk_tasks(api_client, caller, first=2)
    with AssertionCollector(f"Validate collection for {caller.user_id}") as checks:
        _check_seed_records(checks, result, caller.tenant_id)


def test_creating_in_tenant_a_leaves_tenant_b_collection_unchanged(api_client: ApiClient) -> None:
    """Measure each tenant's collection delta after one controlled creation in tenant A."""
    before_a = walk_tasks(api_client, A_ADMIN, first=7)
    before_b = walk_tasks(api_client, B_ADMIN, first=7)
    with AssertionCollector("Verify tenant baselines before creation") as checks:
        _check_seed_records(checks, before_a, Tenant.A)
        _check_seed_records(checks, before_b, Tenant.B)
    additions = _create_batch(api_client, A_ADMIN, before_a, count=1)
    after_a = walk_tasks(api_client, A_ADMIN, first=7)
    after_b = walk_tasks(api_client, B_ADMIN, first=7)
    with AssertionCollector("Validate tenant collection deltas") as checks:
        _check_additions(checks, before_a, additions, after_a)
        checks.equal(after_b.total_count, before_b.total_count, field="tenant B totalCount")
        checks.equal(after_b.records, before_b.records, field="tenant B visible records")


@pytest.mark.assumption
def test_explicit_null_first_in_nullable_variable_returns_bad_request(api_client: ApiClient) -> None:
    """Reject an explicit null for first during argument coercion (A-015, A-021)."""
    response = api_client.execute(
        "query($first: Int) { tasks(first: $first) { totalCount } }",
        token=A_ADMIN.token,
        variables={"first": None},
    )
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    ("document", "variables"),
    [
        pytest.param("{ tasks(first: null) { totalCount } }", {}, id="literal-null"),
        pytest.param(
            "query($first: Int!) { tasks(first: $first) { totalCount } }",
            {"first": None},
            id="required-variable-null",
        ),
    ],
)
def test_other_explicit_null_first_forms_return_bad_request(
    api_client: ApiClient, document: str, variables: dict[str, object]
) -> None:
    """A-015 and A-021. Confirm validation for the two control forms of null first."""
    response = api_client.execute(document, token=A_ADMIN.token, variables=variables)
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
