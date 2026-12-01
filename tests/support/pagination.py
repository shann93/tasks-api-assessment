"""Fetch and validate opaque cursor pages over HTTP."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, auto
from typing import TypedDict, cast

from .assertions import AssertionCollector, assert_graphql_success, validate_collection_structure
from .client import ApiClient
from .constants import DEFAULT_PAGE_SIZE, Identity
from .operations import TASKS


class _FilterDefault(Enum):
    """Distinguish an omitted filter argument from an explicit null."""

    OMITTED = auto()


class TaskEdge(TypedDict):
    """A validated cursor and task node."""

    cursor: str
    node: dict[str, object]


@dataclass(frozen=True)
class TaskPage:
    """One validated page with the wire cursors retained for continuation."""

    total_count: int
    edges: tuple[TaskEdge, ...]
    has_next_page: bool
    end_cursor: str | None

    @property
    def ids(self) -> list[str]:
        """Return task IDs in page order."""
        return [cast(str, edge["node"]["id"]) for edge in self.edges]


@dataclass(frozen=True)
class TaskTraversal:
    """A complete walk through the caller's collection."""

    pages: tuple[TaskPage, ...]

    @property
    def total_count(self) -> int:
        """Return the count verified across all pages."""
        return self.pages[0].total_count

    @property
    def edges(self) -> tuple[TaskEdge, ...]:
        """Return all edges in traversal order."""
        return tuple(edge for page in self.pages for edge in page.edges)

    @property
    def records(self) -> dict[str, dict[str, object]]:
        """Index validated records by ID while preserving traversal order."""
        return {cast(str, edge["node"]["id"]): edge["node"] for edge in self.edges}


def fetch_task_page(
    client: ApiClient,
    caller: Identity,
    variables: Mapping[str, object] | None = None,
    *,
    page_number: int = 1,
) -> TaskPage:
    """Fetch a successful page and check its shape and continuation metadata.

    Args:
        client: The HTTP client for the service under test.
        caller: The authenticated identity and expected tenant.
        variables: Supplied query variables, including explicit nulls if needed.
        page_number: Position used in checkpoint diagnostics.

    Returns:
        The validated page without interpreting the cursor contents.

    Raises:
        AssertionError: The response or page violates a pagination requirement.
    """
    args = dict(variables or {})
    result = assert_graphql_success(client.execute(TASKS, token=caller.token, variables=args), "tasks")
    context = f"caller={caller.user_id}, variables={args!r}"
    with AssertionCollector(f"Validate tasks page {page_number} shape", context=context) as checks:
        validate_collection_structure(checks, result)

    edges = tuple(cast(list[TaskEdge], result["edges"]))
    page_info = cast(dict[str, object], result["pageInfo"])
    page = TaskPage(
        cast(int, result["totalCount"]),
        edges,
        cast(bool, page_info["hasNextPage"]),
        cast(str | None, page_info["endCursor"]),
    )
    first = cast(int, args.get("first", DEFAULT_PAGE_SIZE))
    with AssertionCollector(f"Validate tasks page {page_number} metadata", context=context) as checks:
        checks.check(len(edges) <= first, field="tasks.edges count", expected=f"at most {first}", actual=len(edges))
        for index, edge in enumerate(edges):
            checks.equal(edge["node"]["tenantId"], caller.tenant_id, field=f"tasks.edges[{index}].node.tenantId")
        if edges:
            checks.equal(page.end_cursor, edges[-1]["cursor"], field="tasks.pageInfo.endCursor")
        if page.has_next_page:
            checks.check(bool(edges), field="tasks.edges", expected="a nonempty intermediate page", actual=len(edges))
            checks.check(bool(page.end_cursor), field="tasks.pageInfo.endCursor", expected="a nonempty cursor", actual=page.end_cursor)
    return page


def walk_tasks(
    client: ApiClient,
    caller: Identity,
    *,
    first: int,
    filters: Mapping[str, object] | None | _FilterDefault = _FilterDefault.OMITTED,
    max_pages: int = 1000,
) -> TaskTraversal:
    """Walk the collection using only cursors from validated pages.

    Args:
        client: The HTTP client for the service under test.
        caller: The authenticated identity and expected tenant.
        first: The requested page size.
        filters: The filter object or explicit null. The default omits the filter.
        max_pages: Request limit independent of the server's reported count.

    Returns:
        All pages, with unique IDs and cursors and a verified collection count.

    Raises:
        AssertionError: A page or continuation is invalid or the request limit is reached.
    """
    variables: dict[str, object] = {"first": first}
    if filters is not _FilterDefault.OMITTED:
        variables["filter"] = filters
    pages: list[TaskPage] = []
    seen_ids: set[str] = set()
    seen_cursors: set[str] = set()
    for page_number in range(1, max_pages + 1):
        page = fetch_task_page(client, caller, variables, page_number=page_number)
        total_count = pages[0].total_count if pages else page.total_count
        ids = Counter(page.ids)
        cursors = Counter(edge["cursor"] for edge in page.edges)
        repeated_ids = {key for key, count in ids.items() if count > 1 or key in seen_ids}
        repeated_cursors = {key for key, count in cursors.items() if count > 1 or key in seen_cursors}
        collected = len(seen_ids) + len(ids.keys() - seen_ids)

        with AssertionCollector(f"Validate cursor progress on tasks page {page_number}") as checks:
            checks.equal(page.total_count, total_count, field="tasks.totalCount")
            checks.equal(sorted(repeated_ids), [], field="tasks.edges repeated task IDs")
            checks.equal(sorted(repeated_cursors), [], field="tasks.edges repeated cursors")
            if page.has_next_page:
                checks.check(
                    collected < total_count,
                    field="tasks.pageInfo.hasNextPage",
                    expected=f"more records beyond the {collected} collected for totalCount={total_count}",
                    actual=page.has_next_page,
                )
                checks.check(
                    page.end_cursor not in seen_cursors,
                    field="tasks.pageInfo.endCursor",
                    expected="a cursor beyond the previous pages",
                    actual=page.end_cursor,
                )
            else:
                checks.equal(collected, total_count, field="unique records across tasks pages")

        pages.append(page)
        if not page.has_next_page:
            return TaskTraversal(tuple(pages))
        seen_ids.update(ids)
        seen_cursors.update(cursors)
        variables["after"] = page.end_cursor

    raise AssertionError(f"Tasks traversal exceeded {max_pages} pages for {caller.user_id}: {variables!r}")
