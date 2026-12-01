"""Reusable GraphQL documents for the four assessment operations."""


TASK_FIELDS = """
id
tenantId
name
category
priority
state
createdBy
assignee
assigneePool
externalRefs { system reference }
createdAt
updatedAt
closedAt
"""

TASK = f"""
query ReadTask($id: ID!) {{
    task(id: $id) {{ {TASK_FIELDS} }}
}}
"""

# The field argument's schema default applies when $first is absent. An explicit
# null is still sent through to the non-null argument for negative tests.
TASKS = f"""
query ListTasks($filter: TaskFilter, $first: Int, $after: String) {{
    tasks(filter: $filter, first: $first, after: $after) {{
        totalCount
        edges {{ cursor node {{ {TASK_FIELDS} }} }}
        pageInfo {{ hasNextPage endCursor }}
    }}
}}
"""

CREATE_TASK = f"""
mutation CreateTask($input: CreateTaskInput!) {{
    createTask(input: $input) {{ {TASK_FIELDS} }}
}}
"""

TRANSITION_TASK = f"""
mutation TransitionTask($input: TransitionTaskInput!) {{
    transitionTask(input: $input) {{ {TASK_FIELDS} }}
}}
"""
