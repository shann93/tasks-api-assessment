"""Construct coded GraphQL errors and format safe contract-compatible responses."""

from enum import StrEnum
from typing import Any

from graphql import GraphQLError


class ErrorCode(StrEnum):
    """Contract failure codes plus an internal-failure diagnostic extension."""

    BAD_REQUEST = "BAD_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    FORBIDDEN = "FORBIDDEN"
    CONFLICT = "CONFLICT"
    # Diagnostic extension for unexpected stub failures, outside the API contract.
    INTERNAL_SERVER_ERROR = "INTERNAL_SERVER_ERROR"


def graphql_error(message: str, code: ErrorCode) -> GraphQLError:
    """Construct an error carrying an explicitly assigned extension code.

    Args:
        message: The client-facing description of the expected failure.
        code: The error's contract or diagnostic classification.

    Returns:
        An error ready to raise or format; this helper does not raise it.
    """
    return GraphQLError(message, extensions={"code": code.value})


def format_graphql_error(error: GraphQLError, debug: bool = False) -> dict[str, Any]:
    """Preserve recognized codes and classify uncoded errors for this stub.

    Ordinary field execution failures carry paths in the installed GraphQL-core
    executor; request-validation failures do not. This distinction is a heuristic
    for the current integration, not a universal guarantee for custom executors
    or manually constructed errors. Exceptions escaping execution are handled
    separately by the endpoint.

    INTERNAL_SERVER_ERROR is a diagnostic extension outside the original
    contract. Its message is masked and arbitrary extensions are withheld.

    Args:
        error: The error to classify and format, preserving a recognized code.
        debug: Retained for Ariadne interface compatibility and intentionally
            ignored to prevent disclosure of internal details.

    Returns:
        A client-safe error containing a message, code, and any standard location
        or path metadata supplied by GraphQL-core.
    """
    assigned_code = error.extensions.get("code")
    try:
        code = ErrorCode(assigned_code)
    except (ValueError, TypeError):
        # In the current execution pipeline, GraphQL-core locates ordinary
        # resolver and output-completion errors at a field path. Input coercion
        # and request-validation errors lack one, even with an original exception.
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
