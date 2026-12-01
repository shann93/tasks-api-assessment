"""Check task filters against assignment seeds and controlled inputs."""

from typing import cast
from uuid import uuid4

import pytest

from .support.assertions import AssertionCollector, validate_expected_fields
from .support.client import ApiClient
from .support.constants import A_ADMIN, A_USER1, A_USER2, Category, Priority, TaskState, Tenant
from .support.data import SEED_TASKS, create_collection_task
from .support.pagination import walk_tasks


pytestmark = pytest.mark.assumption  # A-008: filter fields and semantics.
SEED_IDS = frozenset(seed.id for seed in SEED_TASKS)
A_SEED_IDS = frozenset(seed.id for seed in SEED_TASKS if seed.tenant_id == Tenant.A)


@pytest.mark.parametrize(
    ("filters", "expected_seed_ids"),
    [
        pytest.param({"state": TaskState.OPEN}, {"task-01", "task-06", "task-08"}, id="open"),
        pytest.param({"category": Category.BUG}, {"task-01", "task-04", "task-06", "task-08"}, id="bug"),
        pytest.param({"priority": Priority.HIGH}, {"task-01", "task-08"}, id="high"),
        pytest.param({"assignee": A_USER1.user_id}, {"task-02", "task-03"}, id="assignee-a-user1"),
        pytest.param(
            {"assigneePoolContains": A_USER2.user_id}, {"task-01", "task-03", "task-04"}, id="pool-a-user2"
        ),
        pytest.param({"createdBy": A_USER1.user_id}, {"task-05"}, id="creator-a-user1"),
        pytest.param(
            {"state": TaskState.OPEN, "priority": Priority.HIGH}, {"task-01", "task-08"}, id="open-and-high"
        ),
        pytest.param({"state": TaskState.DONE, "category": Category.REQUEST}, set(), id="done-and-request"),
    ],
)
def test_filter_matches_expected_seed_tasks(
    api_client: ApiClient, filters: dict[str, str], expected_seed_ids: set[str]
) -> None:
    """A-008. Check the filter for every returned task and compare known seed membership."""
    result = walk_tasks(api_client, A_ADMIN, first=2, filters=filters)
    records = result.records
    with AssertionCollector("Validate matching tasks", context=f"filter={filters!r}") as checks:
        checks.equal(set(records) & SEED_IDS, expected_seed_ids, field="matching seed IDs")
        for task_id, task in records.items():
            for field, expected in filters.items():
                if field == "assigneePoolContains":
                    pool = cast(list[str], task["assigneePool"])
                    checks.check(
                        expected in pool, field=f"tasks[{task_id}].assigneePool",
                        expected=f"a pool containing {expected!r}", actual=pool,
                    )
                else:
                    checks.equal(task[field], expected, field=f"tasks[{task_id}].{field}")


def test_combined_filter_includes_only_matching_new_tasks(api_client: ApiClient) -> None:
    """A-008. Either condition alone is insufficient for the combined filter."""
    matching_id, expected = create_collection_task(api_client, A_ADMIN, category=Category.BUG, priority=Priority.HIGH)
    wrong_priority, _ = create_collection_task(api_client, A_ADMIN, category=Category.BUG, priority=Priority.LOW)
    wrong_category, _ = create_collection_task(api_client, A_ADMIN, category=Category.REQUEST, priority=Priority.HIGH)
    created_ids = {matching_id, wrong_priority, wrong_category}
    assert len(created_ids) == 3 and not (created_ids & SEED_IDS), f"Creation reused a task ID: {created_ids!r}"
    filters = {"category": Category.BUG, "priority": Priority.HIGH}
    records = walk_tasks(api_client, A_ADMIN, first=2, filters=filters).records
    with AssertionCollector("Validate combined filters on new tasks") as checks:
        checks.equal(set(records) & SEED_IDS, {"task-01", "task-08"}, field="matching seed IDs")
        checks.equal(set(records) & created_ids, {matching_id}, field="matching new IDs")
        if matching_id in records:
            validate_expected_fields(checks, records[matching_id], expected, path=f"tasks[{matching_id}]")
        for task_id, task in records.items():
            validate_expected_fields(checks, task, filters, path=f"tasks[{task_id}]")


def test_filter_for_unknown_creator_returns_empty_collection(api_client: ApiClient) -> None:
    """A-008. A generated creator ID cannot belong to any fixed assessment identity."""
    result = walk_tasks(api_client, A_ADMIN, first=2, filters={"createdBy": str(uuid4())})
    with AssertionCollector("Validate collection for unknown creator") as checks:
        checks.equal(result.total_count, 0, field="tasks.totalCount")
        checks.equal(result.edges, (), field="tasks.edges")
        checks.equal(result.pages[-1].has_next_page, False, field="tasks.pageInfo.hasNextPage")


@pytest.mark.parametrize(
    "filters",
    [
        pytest.param(None, id="null-filter"),
        pytest.param({}, id="empty-filter"),
        pytest.param({"state": None, "assignee": None}, id="null-filter-fields"),
    ],
)
def test_inactive_filters_match_omitted_filter(api_client: ApiClient, filters: dict[str, object] | None) -> None:
    """A-008. Walk both collections while data is unchanged."""
    baseline = walk_tasks(api_client, A_ADMIN, first=10)
    filtered = walk_tasks(api_client, A_ADMIN, first=10, filters=filters)
    with AssertionCollector("Validate inactive filter", context=f"filter={filters!r}") as checks:
        checks.equal(set(baseline.records) & SEED_IDS, A_SEED_IDS, field="unfiltered seed IDs")
        checks.equal(set(filtered.records) & SEED_IDS, A_SEED_IDS, field="filtered seed IDs")
        checks.equal(filtered.total_count, baseline.total_count, field="tasks.totalCount")
        checks.equal(filtered.records, baseline.records, field="task records")
