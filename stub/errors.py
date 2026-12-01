"""Construct coded GraphQL errors and format safe contract-compatible responses."""

from enum import StrEnum
from traceback import walk_tb
from typing import Any

from graphql import GraphQLError, VariableNode
from graphql.execution import get_argument_values
from graphql.utilities import validate_input_literal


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


def _is_argument_validation_error(error: GraphQLError) -> bool:
    """Identify a variable rejected during GraphQL-core's runtime argument validation.

    Args:
        error: A located execution error returned by GraphQL-core.

    Returns:
        Whether the original error came from GraphQL-core's argument validation.
    """
    original = error.original_error
    if not isinstance(original, GraphQLError) or not original.nodes:
        return False
    if not all(isinstance(node, VariableNode) for node in original.nodes):
        return False

    # Located errors carry no phase marker. This traceback check depends on
    # GraphQL-core's execution implementation. Revalidate it when upgrading.
    # A stack that crosses into application code is still treated as internal.
    frames = set()
    for frame, _ in walk_tb(original.__traceback__):
        if not frame.f_globals.get("__name__", "").startswith("graphql."):
            return False
        frames.add(frame.f_code)
    return get_argument_values.__code__ in frames and validate_input_literal.__code__ in frames


def format_graphql_error(error: GraphQLError, debug: bool = False) -> dict[str, Any]:
    """Preserve recognized codes and classify uncoded errors for this stub.

    GraphQL-core reports pre-execution validation failures without a response
    path. Variable errors during argument validation can carry a path too, so
    check their origin before treating a located error as internal. Exceptions
    escaping execution are handled separately by the endpoint.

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
        code = (
            ErrorCode.INTERNAL_SERVER_ERROR
            if error.path is not None and not _is_argument_validation_error(error)
            else ErrorCode.BAD_REQUEST
        )

    formatted = error.formatted
    if code is ErrorCode.INTERNAL_SERVER_ERROR:
        formatted["message"] = "Internal server error"
    # Never forward debug context or arbitrary exception extensions to clients.
    formatted["extensions"] = {"code": code.value}
    return formatted
