"""Validate response prerequisites and group independent contract assertions."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from types import TracebackType
from typing import NoReturn, Self, TypeGuard, TypeVar

import requests

from .constants import Category, ErrorCode, Priority, TaskState


_MISSING = object()
_BODY_PREVIEW_LENGTH = 1000
_T = TypeVar("_T")


class AssertionCollector:
    """Report every discrepancy within a checkpoint before dependent work runs."""

    def __init__(self, checkpoint: str, *, context: str | None = None) -> None:
        """Start a checkpoint with its own discrepancy list.

        Args:
            checkpoint: Name of the response or workflow step being checked.
            context: Optional request or response details for the failure.
        """
        self.checkpoint = checkpoint
        self.context = context
        self._failures: list[str] = []

    def __enter__(self) -> Self:
        """Return this checkpoint for independent checks.

        Returns:
            The active collector.
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Report collected failures after a normal exit.

        Args:
            exc_type: Type of any exception raised in the block.
            exc: Exception raised in the block, if any.
            traceback: Traceback supplied by the context manager protocol.

        Raises:
            AssertionError: One diagnostic containing all collected discrepancies.
        """
        if exc_type is None and self._failures:
            lines = [f"{self.checkpoint} ({len(self._failures)} discrepancies)"]
            if self.context:
                lines.append(self.context)
            lines.extend(f"  - {failure}" for failure in self._failures)
            raise AssertionError("\n".join(lines))

    def check(self, condition: bool, *, field: str, expected: str, actual: object) -> None:
        """Record a failed condition without interrupting independent checks.

        Args:
            condition: Whether the check passed.
            field: Field name or logical response path.
            expected: Description of the expected condition.
            actual: Actual value to show on failure.
        """
        if not condition:
            actual_text = "<missing>" if actual is _MISSING else repr(actual)
            self._failures.append(f"{field}: expected {expected}, got {actual_text}")

    def equal(self, actual: object, expected: object, *, field: str) -> None:
        """Compare a field value and distinguish missing fields from null.

        Args:
            actual: Value from the response or preceding operation.
            expected: Independently known value.
            field: Field name or logical response path.
        """
        matches = actual is not _MISSING and actual == expected
        if isinstance(actual, (bool, int)) and isinstance(expected, (bool, int)):
            matches = matches and isinstance(actual, bool) == isinstance(expected, bool)
        self.check(matches, field=field, expected=repr(expected), actual=actual)

    def is_type(self, actual: object, expected: type[_T], *, field: str) -> TypeGuard[_T]:
        """Validate a value's type before checking dependent details.

        Args:
            actual: The value to inspect.
            expected: Required Python type after JSON decoding.
            field: Field name or logical response path.

        Returns:
            Whether the value has the expected type.
        """
        valid = isinstance(actual, expected) and not (expected is int and isinstance(actual, bool))
        self.check(valid, field=field, expected=expected.__name__, actual=actual)
        return valid

    def field(
        self,
        record: Mapping[str, object],
        key: str,
        expected: type[_T],
        *,
        path: str = "",
        nullable: bool = False,
    ) -> _T | None:
        """Check and extract a required field for use in dependent checks.

        Args:
            record: An object whose structure has already been checked.
            key: Required field name.
            expected: Expected Python type of a non-null value.
            path: Path to the containing object.
            nullable: Whether an explicit null is valid.

        Returns:
            The correctly typed value, or None for a nullable null or a failure.
        """
        actual = record.get(key, _MISSING)
        if nullable and actual is None:
            return None
        field_path = f"{path}.{key}" if path else key
        if not self.is_type(actual, expected, field=field_path):
            return None
        return actual


def _response_context(response: requests.Response) -> str:
    """Format a bounded body preview for response diagnostics.

    Args:
        response: The original HTTP response.

    Returns:
        A status and body preview without any request headers.
    """
    text = response.text
    preview = text[:_BODY_PREVIEW_LENGTH]
    if len(text) > _BODY_PREVIEW_LENGTH:
        preview += "…"
    return f"HTTP {response.status_code}, body={preview!r}"


def assert_http_status(response: requests.Response, expected: int) -> None:
    """Check the status and include a bounded body preview on failure."""
    if response.status_code != expected:
        raise AssertionError(f"Expected HTTP {expected}, got {_response_context(response)}")


class _NonstandardJSONConstant(ValueError):
    """The decoder encountered an unquoted constant outside the JSON grammar."""


def _reject_json_constant(token: str) -> NoReturn:
    """Reject an unquoted constant supplied by the JSON decoder.

    Args:
        token: The nonstandard numeric token.

    Raises:
        _NonstandardJSONConstant: The token is invalid JSON.
    """
    raise _NonstandardJSONConstant(f"Nonstandard JSON constant: {token}")


def assert_json_object(response: requests.Response, *, status: int = 200) -> dict[str, object]:
    """Check the prerequisites for validating a JSON response.

    Args:
        response: The original HTTP response.
        status: The expected HTTP status code.

    Returns:
        The decoded top-level JSON object.

    Raises:
        AssertionError: The status, JSON syntax, or top-level type is incorrect.
    """
    assert_http_status(response, status)
    try:
        body = response.json(parse_constant=_reject_json_constant)
    except (requests.exceptions.JSONDecodeError, _NonstandardJSONConstant) as exc:
        raise AssertionError(f"Expected valid JSON ({exc}). {_response_context(response)}") from None
    if not isinstance(body, dict):
        raise AssertionError(
            f"Expected a top-level JSON object, got {type(body).__name__}. {_response_context(response)}"
        )
    return body


def assert_graphql_success(response: requests.Response, operation: str) -> dict[str, object]:
    """Extract a successful object result for one of the four API operations.

    Args:
        response: The original HTTP response.
        operation: Result key under data, such as createTask.

    Returns:
        The operation's result object for subsequent scenario checks.

    Raises:
        AssertionError: A prerequisite or success envelope check failed.
    """
    body = assert_json_object(response)
    result: dict[str, object] | None = None
    with AssertionCollector(f"Validate {operation} success", context=_response_context(response)) as checks:
        checks.check("errors" not in body, field="errors", expected="absent", actual=body.get("errors"))
        data = checks.field(body, "data", dict)
        if data is not None:
            checks.equal(set(data), {operation}, field="data keys")
            result = checks.field(data, operation, dict, path="data")
    # Any missing or mistyped result already failed the checkpoint.
    assert result is not None
    return result


def assert_graphql_error(response: requests.Response, code: ErrorCode | str) -> None:
    """Check the failure envelope and expected code on every error entry.

    Args:
        response: The original HTTP response.
        code: Expected GraphQL error code.

    Raises:
        AssertionError: A prerequisite or failure envelope check failed.
    """
    body = assert_json_object(response)
    with AssertionCollector("Validate GraphQL failure", context=_response_context(response)) as checks:
        checks.equal(body.get("data", _MISSING), None, field="data")
        errors = checks.field(body, "errors", list)
        if errors is None:
            return
        checks.check(bool(errors), field="errors", expected="a nonempty list", actual=errors)
        for index, error in enumerate(errors):
            path = f"errors[{index}]"
            if not checks.is_type(error, dict, field=path):
                continue
            checks.field(error, "message", str, path=path)
            extensions = checks.field(error, "extensions", dict, path=path)
            if extensions is not None:
                actual_code = checks.field(extensions, "code", str, path=f"{path}.extensions")
                if actual_code is not None:
                    checks.equal(actual_code, str(code), field=f"{path}.extensions.code")


def validate_task_structure(checks: AssertionCollector, task: object, *, path: str = "task") -> None:
    """Check task field types and contract enums using an existing checkpoint.

    Timestamp fields follow the exposed schema's string types. Timestamp format
    and business relationships belong to scenario assertions.

    Args:
        checks: Checkpoint that receives validation discrepancies.
        task: Decoded task result or collection node.
        path: Path to the task in the response.
    """
    if not checks.is_type(task, dict, field=path):
        return
    for key in ("id", "tenantId", "name", "createdBy", "createdAt", "updatedAt"):
        checks.field(task, key, str, path=path)
    for key in ("assignee", "closedAt"):
        checks.field(task, key, str, path=path, nullable=True)
    for key, enum in (("category", Category), ("priority", Priority), ("state", TaskState)):
        value = checks.field(task, key, str, path=path)
        if value is not None:
            allowed = tuple(member.value for member in enum)
            checks.check(value in allowed, field=f"{path}.{key}", expected=f"one of {allowed}", actual=value)
    pool = checks.field(task, "assigneePool", list, path=path)
    if pool is not None:
        for index, member in enumerate(pool):
            checks.is_type(member, str, field=f"{path}.assigneePool[{index}]")
    references = checks.field(task, "externalRefs", list, path=path)
    if references is not None:
        for index, reference in enumerate(references):
            ref_path = f"{path}.externalRefs[{index}]"
            if checks.is_type(reference, dict, field=ref_path):
                checks.field(reference, "system", str, path=ref_path)
                checks.field(reference, "reference", str, path=ref_path)


def validate_expected_fields(
    checks: AssertionCollector,
    actual: Mapping[str, object],
    expected: Mapping[str, object],
    *,
    path: str = "task",
) -> None:
    """Compare independently known values on a previously extracted object.

    Args:
        checks: Checkpoint that receives validation discrepancies.
        actual: The decoded response object.
        expected: The fields and values known to this scenario.
        path: Path to the object in the response.
    """
    for key, value in expected.items():
        checks.equal(actual.get(key, _MISSING), value, field=f"{path}.{key}")


def parse_utc_timestamp(
    checks: AssertionCollector, record: Mapping[str, object], field: str, *, path: str = "task",
) -> datetime | None:
    """Parse an ISO 8601 UTC timestamp or record a discrepancy in the checkpoint."""
    raw = checks.field(record, field, str, path=path)
    if raw is None:
        return None
    try:
        timestamp = datetime.fromisoformat(raw)
    except ValueError:
        checks.check(False, field=f"{path}.{field}", expected="an ISO 8601 datetime", actual=raw)
        return None
    if timestamp.utcoffset() != timedelta(0):
        checks.check(False, field=f"{path}.{field}", expected="a UTC datetime", actual=raw)
        return None
    return timestamp


def validate_collection_structure(
    checks: AssertionCollector, collection: object, *, path: str = "tasks"
) -> None:
    """Check pagination and node shapes without imposing traversal expectations.

    Args:
        checks: Checkpoint that receives validation discrepancies.
        collection: The decoded tasks result.
        path: Path to the collection in the response.
    """
    if not checks.is_type(collection, dict, field=path):
        return
    checks.field(collection, "totalCount", int, path=path)
    edges = checks.field(collection, "edges", list, path=path)
    if edges is not None:
        for index, edge in enumerate(edges):
            edge_path = f"{path}.edges[{index}]"
            if checks.is_type(edge, dict, field=edge_path):
                checks.field(edge, "cursor", str, path=edge_path)
                node = checks.field(edge, "node", dict, path=edge_path)
                if node is not None:
                    validate_task_structure(checks, node, path=f"{edge_path}.node")
    page_info = checks.field(collection, "pageInfo", dict, path=path)
    if page_info is not None:
        checks.field(page_info, "hasNextPage", bool, path=f"{path}.pageInfo")
        checks.field(page_info, "endCursor", str, nullable=True, path=f"{path}.pageInfo")
