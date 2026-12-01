from enum import StrEnum
from typing import Any

from graphql import GraphQLError


class ErrorCode(StrEnum):
    BAD_REQUEST = "BAD_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    FORBIDDEN = "FORBIDDEN"
    CONFLICT = "CONFLICT"
    # Diagnostic extension for unexpected stub failures, outside the API contract.
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"


def graphql_error(message: str, code: ErrorCode) -> GraphQLError:
    return GraphQLError(message, extensions={"code": code.value})


def format_graphql_error(error: GraphQLError, debug: bool = False) -> dict[str, Any]:
    """Classify located execution errors separately from request failures."""
    assigned_code = error.extensions.get("code")
    try:
        code = ErrorCode(assigned_code)
    except (ValueError, TypeError):
        # GraphQL-core locates resolver and output-completion errors at a field
        # path. Input coercion and request-validation errors have no field path,
        # even when they wrap an original exception.
        code = (
            ErrorCode.INTERNAL_SERVER_ERROR
            if error.path is not None
            else ErrorCode.BAD_REQUEST
        )

    formatted = error.formatted
    if code is ErrorCode.INTERNAL_SERVER_ERROR:
        formatted["message"] = "Internal server error"
    # Never forward debug context or arbitrary exception extensions to clients.
    formatted["extensions"] = {"code": code.value}
    return formatted
