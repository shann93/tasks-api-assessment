"""Validate and persist task creation and workflow transitions."""

from typing import cast
from uuid import uuid4

from ariadne import MutationType
from graphql import GraphQLResolveInfo

from .auth import TOKEN_USERS
from .errors import ErrorCode, graphql_error
from .models import (
    CreateTaskInput,
    ExternalRef,
    RequestContext,
    Task,
    TaskEvent,
    TaskState,
    TaskStore,
    TransitionTaskInput,
    User,
    UserRole,
)
from .task_lookup import get_tenant_task
from .timestamps import utc_timestamp


MIN_NAME_LENGTH = 1
MAX_NAME_LENGTH = 100

TRANSITIONS: dict[tuple[TaskState, TaskEvent], TaskState] = {
    (TaskState.OPEN, TaskEvent.CLAIM): TaskState.IN_PROGRESS,
    (TaskState.IN_PROGRESS, TaskEvent.SUBMIT_FOR_REVIEW): TaskState.IN_REVIEW,
    (TaskState.IN_REVIEW, TaskEvent.COMPLETE): TaskState.DONE,
    (TaskState.OPEN, TaskEvent.CANCEL): TaskState.CANCELED,
    (TaskState.IN_PROGRESS, TaskEvent.CANCEL): TaskState.CANCELED,
    (TaskState.IN_REVIEW, TaskEvent.CANCEL): TaskState.CANCELED,
}
TERMINAL_STATES = frozenset({TaskState.DONE, TaskState.CANCELED})

mutation = MutationType()


def _validate_external_refs(
    references: list[ExternalRef], store: TaskStore, tenant_id: str
) -> None:
    """Check nonblank reference pairs and tenant-scoped uniqueness before insertion.

    Values are compared exactly, without trimming or case normalization. Existing
    references remain reserved regardless of task state. Validation order does
    not establish a contract for inputs with multiple simultaneous violations.

    Args:
        references: The reference pairs supplied for the new task.
        store: Existing tasks, scanned only when there are supplied references.
        tenant_id: The caller's tenant, within which pairs must be unique.

    Raises:
        GraphQLError: BAD_REQUEST for blank components, or CONFLICT for duplicate
            pairs in the request or any existing task in the same tenant.
    """
    if not references:
        return

    pairs: set[tuple[str, str]] = set()
    for reference in references:
        system, value = reference["system"], reference["reference"]
        if not system.strip() or not value.strip():
            raise graphql_error("External reference components must not be blank", ErrorCode.BAD_REQUEST)
        pair = (system, value)
        if pair in pairs:
            raise graphql_error("Duplicate external reference", ErrorCode.CONFLICT)
        pairs.add(pair)

    for task in store.values():
        if task["tenantId"] == tenant_id:
            for reference in task["externalRefs"]:
                if (reference["system"], reference["reference"]) in pairs:
                    raise graphql_error("Duplicate external reference", ErrorCode.CONFLICT)


@mutation.field("createTask")
def resolve_create_task(_: object, info: GraphQLResolveInfo, input: CreateTaskInput) -> Task:
    """Create a tenant-owned task after all validation and construction succeed.

    GraphQL supplies types, nullability checks, and defaults. This resolver checks
    domain constraints and inserts one complete record. Pool and reference copies
    prevent persisted mutable collections from aliasing the caller's input.

    Args:
        _: The unused GraphQL root value.
        info: Execution information containing the authenticated request context.
        input: Coerced creation values, including defaults supplied by the schema.

    Returns:
        The persisted task with a UUIDv4 ID and server-controlled initial fields.

    Raises:
        GraphQLError: BAD_REQUEST for invalid names or pools, or BAD_REQUEST or
            CONFLICT for invalid external references. Validation failures leave
            the datastore unchanged.
    """
    context = cast(RequestContext, info.context)
    user, store = context["user"], context["store"]
    name = input["name"].strip()
    if not MIN_NAME_LENGTH <= len(name) <= MAX_NAME_LENGTH:
        raise graphql_error(
            f"name must contain {MIN_NAME_LENGTH} to {MAX_NAME_LENGTH} characters after trimming",
            ErrorCode.BAD_REQUEST,
        )

    tenant_users = {
        identity.user_id for identity in TOKEN_USERS.values()
        if identity.tenant_id == user.tenant_id
    }
    if any(member not in tenant_users for member in input["assigneePool"]):
        raise graphql_error("Assignee pool members must be known users of your tenant", ErrorCode.BAD_REQUEST)
    _validate_external_refs(input["externalRefs"], store, user.tenant_id)

    task_id = str(uuid4())
    while task_id in store:
        task_id = str(uuid4())
    timestamp = utc_timestamp()
    task: Task = {
        "id": task_id,
        "tenantId": user.tenant_id,
        "name": name,
        "category": input["category"],
        "priority": input["priority"],
        "state": TaskState.OPEN,
        "createdBy": user.user_id,
        "assignee": None,
        "assigneePool": list(input["assigneePool"]),
        "externalRefs": [reference.copy() for reference in input["externalRefs"]],
        "createdAt": timestamp,
        "updatedAt": timestamp,
        "closedAt": None,
    }
    store[task_id] = task
    return task


def _can_transition(task: Task, event: TaskEvent, user: User) -> bool:
    """Check the caller's permission after tenant and state checks have passed.

    Args:
        task: The task in the caller's tenant.
        event: The event allowed from the task's current state.
        user: The authenticated caller.

    Returns:
        Whether the caller may perform the event.
    """
    if event is TaskEvent.CLAIM:
        return not task["assigneePool"] or user.user_id in task["assigneePool"]
    if event in (TaskEvent.SUBMIT_FOR_REVIEW, TaskEvent.COMPLETE):
        return user.user_id == task["assignee"]
    return event is TaskEvent.CANCEL and (
        user.user_id == task["createdBy"] or user.role is UserRole.ADMIN
    )


@mutation.field("transitionTask")
def resolve_transition_task(
    _: object, info: GraphQLResolveInfo, input: TransitionTaskInput
) -> Task:
    """Apply one authorized workflow transition to a tenant-owned task.

    GraphQL validates input before the resolver runs. The resolver checks tenant
    visibility, then state validity, then permissions. It replaces the stored
    record only after constructing the complete update.

    Args:
        _: The unused GraphQL root value.
        info: Execution information containing the authenticated request context.
        input: The coerced task ID and workflow event.

    Returns:
        The updated task with its new state and timestamps.

    Raises:
        GraphQLError: NOT_FOUND for invisible tasks, CONFLICT for invalid state
            and event combinations, or FORBIDDEN for unauthorized callers.
    """
    context = cast(RequestContext, info.context)
    user, store = context["user"], context["store"]
    task_id, event = input["taskId"], input["event"]
    task = get_tenant_task(store, task_id, user.tenant_id)
    destination = TRANSITIONS.get((task["state"], event))
    if destination is None:
        raise graphql_error("Event is not allowed from the current state", ErrorCode.CONFLICT)
    if not _can_transition(task, event, user):
        raise graphql_error("Caller may not perform this event", ErrorCode.FORBIDDEN)

    timestamp = utc_timestamp()
    updated = task.copy()
    updated["state"] = destination
    updated["updatedAt"] = timestamp
    updated["closedAt"] = timestamp if destination in TERMINAL_STATES else None
    # CLAIM assigns the task. Later events, including cancellation, keep the assignee.
    if event is TaskEvent.CLAIM:
        updated["assignee"] = user.user_id
    store[task_id] = updated
    return updated
