"""Resolve tenant-isolated task reads, filtering, and forward cursor pagination."""

import base64
import binascii
from typing import cast

from ariadne import QueryType
from graphql import GraphQLResolveInfo

from .errors import ErrorCode, graphql_error
from .models import RequestContext, Task, TaskConnection, TaskEdge, TaskFilter


DEFAULT_PAGE_SIZE = 10
MIN_PAGE_SIZE = 1
MAX_PAGE_SIZE = 50
INVALID_CURSOR_MESSAGE = "Invalid cursor for this task collection"

query = QueryType()


def _encode_cursor(task_id: str) -> str:
    """Encode a record ID without exposing cursor structure as an API guarantee.

    Args:
        task_id: The ID of the record represented by the cursor.

    Returns:
        A deterministic Base64 encoding of the UTF-8 ID, without signing or expiry.
    """
    return base64.b64encode(task_id.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> str:
    """Decode a nonempty cursor and reject malformed or noncanonical encodings.

    Args:
        cursor: The opaque continuation value supplied by the caller.

    Returns:
        The record ID, which must still be found in the matching collection.

    Raises:
        GraphQLError: The cursor is empty or is not a canonical UTF-8 ID encoding.
    """
    try:
        task_id = base64.b64decode(cursor, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise graphql_error(INVALID_CURSOR_MESSAGE, ErrorCode.BAD_REQUEST) from exc
    if not task_id or _encode_cursor(task_id) != cursor:
        raise graphql_error(INVALID_CURSOR_MESSAGE, ErrorCode.BAD_REQUEST)
    return task_id


def _matches_filter(task: Task, filters: TaskFilter) -> bool:
    """Apply all active filter conditions without interpreting IDs as permissions.

    Args:
        task: A task already restricted to the caller's tenant.
        filters: Conditions whose omitted or null values impose no restriction.

    Returns:
        Whether every active condition matches the task.
    """
    return (
        (filters.get("state") is None or task["state"] == filters["state"])
        and (filters.get("category") is None or task["category"] == filters["category"])
        and (filters.get("priority") is None or task["priority"] == filters["priority"])
        and (filters.get("assignee") is None or task["assignee"] == filters["assignee"])
        and (
            filters.get("assigneePoolContains") is None
            or filters["assigneePoolContains"] in task["assigneePool"]
        )
        and (filters.get("createdBy") is None or task["createdBy"] == filters["createdBy"])
    )


@query.field("task")
def resolve_task(_: object, info: GraphQLResolveInfo, id: str) -> Task:
    """Read a task visible to any authenticated user of its tenant.

    Args:
        _: The unused GraphQL root value.
        info: Execution information containing the authenticated request context.
        id: The task ID to retrieve.

    Returns:
        The complete task record without modifying it.

    Raises:
        GraphQLError: NOT_FOUND for both unknown and cross-tenant tasks.
    """
    context = cast(RequestContext, info.context)
    task = context["store"].get(id)
    if task is None or task["tenantId"] != context["user"].tenant_id:
        raise graphql_error("Task not found", ErrorCode.NOT_FOUND)
    return task


@query.field("tasks")
def resolve_tasks(
    _: object,
    info: GraphQLResolveInfo,
    filter: TaskFilter | None = None,
    first: int = DEFAULT_PAGE_SIZE,
    after: str | None = None,
) -> TaskConnection:
    """Read a filtered page after restricting the collection to the caller's tenant.

    GraphQL validates input types and nullability; this resolver enforces page
    bounds and cursor membership. The count covers all matches before pagination.
    Reads sort a new list and do not mutate stored tasks or nested collections.

    Args:
        _: The unused GraphQL root value.
        info: Execution information containing the authenticated request context.
        filter: Conditions combined with AND; null and empty filters are unrestricted.
        first: Maximum number of edges in the page.
        after: An optional cursor identifying a record in the matching collection.

    Returns:
        Matching edges, total count, and continuation information.

    Raises:
        GraphQLError: BAD_REQUEST for page sizes outside the allowed range or
            cursors that cannot identify a record in the matching collection.
    """
    if not MIN_PAGE_SIZE <= first <= MAX_PAGE_SIZE:
        raise graphql_error(
            f"first must be between {MIN_PAGE_SIZE} and {MAX_PAGE_SIZE}",
            ErrorCode.BAD_REQUEST,
        )
    context = cast(RequestContext, info.context)
    matches = [
        task for task in context["store"].values()
        if task["tenantId"] == context["user"].tenant_id
        and _matches_filter(task, filter or {})
    ]
    # Fixed-width UTC timestamps sort chronologically as strings. ID breaks
    # creation-time ties deterministically without relying on insertion order.
    matches.sort(key=lambda task: (task["createdAt"], task["id"]))
    start = 0
    if after is not None:
        task_id = _decode_cursor(after)
        for index, task in enumerate(matches):
            if task["id"] == task_id:
                start = index + 1
                break
        else:
            raise graphql_error(INVALID_CURSOR_MESSAGE, ErrorCode.BAD_REQUEST)

    page = matches[start:start + first]
    edges: list[TaskEdge] = [
        {"cursor": _encode_cursor(task["id"]), "node": task} for task in page
    ]
    return {
        "totalCount": len(matches),
        "edges": edges,
        "pageInfo": {
            "hasNextPage": start + len(page) < len(matches),
            "endCursor": edges[-1]["cursor"] if edges else None,
        },
    }
