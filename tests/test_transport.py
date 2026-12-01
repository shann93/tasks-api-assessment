"""Black-box checks for authentication, JSON parsing, and GraphQL validation."""

from http import HTTPStatus

import pytest

from .support.assertions import (
    AssertionCollector,
    assert_graphql_error,
    assert_graphql_success,
    validate_expected_fields,
)
from .support.client import ApiClient
from .support.constants import A_ADMIN, A_USER1, A_USER2, A_USER3, B_ADMIN, ErrorCode, Identity
from .support.operations import TASK


JSON_HEADERS = {"Content-Type": "application/json"}
UNKNOWN_TOKEN = "unknown-assessment-token"


@pytest.mark.parametrize(
    "token",
    [pytest.param(None, id="missing-header"), pytest.param(UNKNOWN_TOKEN, id="unknown-token")],
)
def test_unauthenticated_task_read_returns_401(api_client: ApiClient, token: str | None) -> None:
    """Reject missing or unknown credentials on a valid task lookup."""
    response = api_client.execute(TASK, token=token, variables={"id": "task-01"})
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.text[:1000]


@pytest.mark.parametrize(
    ("identity", "task_id"),
    [
        pytest.param(A_ADMIN, "task-01", id="a-admin"),
        pytest.param(A_USER1, "task-03", id="a-user1"),
        pytest.param(A_USER2, "task-04", id="a-user2"),
        pytest.param(A_USER3, "task-08", id="a-user3", marks=pytest.mark.assumption),
        pytest.param(B_ADMIN, "task-07", id="b-admin"),
    ],
)
def test_valid_token_can_read_tenant_task(api_client: ApiClient, identity: Identity, task_id: str) -> None:
    """Accept each known token. The unrelated a-user3 read relies on A-012."""
    response = api_client.execute(TASK, token=identity.token, variables={"id": task_id})
    task = assert_graphql_success(response, "task")
    with AssertionCollector(f"Validate authenticated read for {identity.user_id}") as checks:
        validate_expected_fields(checks, task, {"id": task_id, "tenantId": identity.tenant_id})


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("", id="empty-body"),
        pytest.param('{"query":"{ __typename }"', id="truncated-object"),
        pytest.param('{"query":}', id="missing-json-value"),
        # An unused variable lets the query succeed if the parser accepts the token.
        pytest.param('{"query":"{ __typename }","variables":{"ignored":NaN}}', id="unquoted-nan"),
        pytest.param('{"query":"{ __typename }","variables":{"ignored":Infinity}}', id="unquoted-infinity"),
        pytest.param(
            '{"query":"{ __typename }","variables":{"ignored":-Infinity}}',
            id="unquoted-negative-infinity",
        ),
    ],
)
def test_malformed_json_returns_400(api_client: ApiClient, body: str) -> None:
    """Check JSON parsing with valid authentication and a raw request body."""
    response = api_client.post_raw(body, token=A_ADMIN.token, headers=JSON_HEADERS)
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.text[:1000]


@pytest.mark.assumption
@pytest.mark.parametrize(
    "token",
    [pytest.param(None, id="missing-header"), pytest.param(UNKNOWN_TOKEN, id="unknown-token")],
)
def test_authentication_precedes_json_parsing(api_client: ApiClient, token: str | None) -> None:
    """A-020. Return 401 when credentials and JSON are both invalid."""
    response = api_client.post_raw('{', token=token, headers=JSON_HEADERS)
    assert response.status_code == HTTPStatus.UNAUTHORIZED, response.text[:1000]


@pytest.mark.assumption
@pytest.mark.parametrize(
    "document",
    [pytest.param("{ task(", id="invalid-document"), pytest.param("{ unknownTaskField }", id="unknown-field")],
)
def test_invalid_graphql_document_returns_bad_request(api_client: ApiClient, document: str) -> None:
    """A-021. Document validation failures use the HTTP 200 error envelope."""
    response = api_client.execute(document, token=A_ADMIN.token)
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    "variables",
    [
        pytest.param({}, id="missing-id"),
        pytest.param({"id": None}, id="null-id"),
        pytest.param({"id": ["task-01"]}, id="list-id"),
    ],
)
def test_invalid_task_id_variable_returns_bad_request(
    api_client: ApiClient, variables: dict[str, object]
) -> None:
    """A-021. Check variable validation for the inferred required ID argument."""
    response = api_client.execute(TASK, token=A_ADMIN.token, variables=variables)
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)


@pytest.mark.assumption
@pytest.mark.parametrize(
    "body",
    [pytest.param('{}', id="missing-query"), pytest.param('{"query":42}', id="non-string-query")],
)
def test_invalid_graphql_envelope_returns_bad_request(api_client: ApiClient, body: str) -> None:
    """A-021. Valid JSON with an invalid GraphQL envelope returns HTTP 200."""
    response = api_client.post_raw(body, token=A_ADMIN.token, headers=JSON_HEADERS)
    assert_graphql_error(response, ErrorCode.BAD_REQUEST)
