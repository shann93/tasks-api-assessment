"""Look up tasks within a tenant without revealing records owned by others."""

from .errors import ErrorCode, graphql_error
from .models import Task, TaskStore


def get_tenant_task(store: TaskStore, task_id: str, tenant_id: str) -> Task:
    """Find a task visible to the supplied tenant.

    Args:
        store: The application's task records.
        task_id: The opaque ID to look up.
        tenant_id: The tenant allowed to access the record.

    Returns:
        The stored record, left unmodified.

    Raises:
        GraphQLError: The same NOT_FOUND error for missing and cross-tenant IDs.
    """
    task = store.get(task_id)
    if task is None or task["tenantId"] != tenant_id:
        raise graphql_error("Task not found", ErrorCode.NOT_FOUND)
    return task
