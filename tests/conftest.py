"""Pytest fixtures and one availability check before the test run."""

import pytest

from .support.client import ApiClient, TransportError
from .support.config import BASE_URL_ENV, ApiConfig, load_config
from .support.constants import A_ADMIN


_PREFLIGHT = pytest.StashKey[tuple[ApiConfig, int]]()


@pytest.hookimpl(tryfirst=True)
def pytest_runtestloop(session: pytest.Session) -> bool | None:
    """Gate test execution on a single read-only HTTP probe.

    Report an infrastructure failure through pytest's collection reporting
    channel so terminal and JUnit output both record one error.

    Args:
        session: The collected pytest session.

    Returns:
        True to stop the test loop on infrastructure failure, or None to let
        pytest proceed normally.
    """
    options = session.config
    if not session.items or options.getoption("collectonly"):
        return None
    if session.testsfailed and not options.getoption("continue_on_collection_errors"):
        return None

    try:
        config = load_config()
    except ValueError as exc:
        failure = str(exc)
    else:
        try:
            response = ApiClient(config).execute("{ __typename }", token=A_ADMIN.token)
        except TransportError as exc:
            failure = f"{exc}. Start the API or check {BASE_URL_ENV} and connectivity."
        else:
            status = response.status_code
            if not (300 <= status < 400 or status in (404, 405)):
                # Reachable application errors belong to the scenario assertions.
                options.stash[_PREFLIGHT] = (config, status)
                return None
            failure = (
                f"POST {config.endpoint} returned HTTP {status}. "
                f"Check that {BASE_URL_ENV} points to the service base URL "
                "and that the endpoint accepts POST without redirects."
            )

    options.hook.pytest_collectreport(
        report=pytest.CollectReport(
            nodeid="API preflight",
            outcome="failed",
            longrepr=f"API infrastructure preflight failed: {failure}",
            result=[],
        ),
    )
    return True


@pytest.fixture(scope="session")
def api_config(pytestconfig: pytest.Config) -> ApiConfig:
    """Expose the validated configuration used by the availability check.

    Args:
        pytestconfig: The active pytest configuration.

    Returns:
        The service configuration for this run.
    """
    return pytestconfig.stash[_PREFLIGHT][0]


@pytest.fixture(scope="session")
def api_client(api_config: ApiConfig) -> ApiClient:
    """Share a stateless HTTP client across API scenarios.

    Args:
        api_config: Validated connection settings for this run.

    Returns:
        A client whose requests supply authentication individually.
    """
    return ApiClient(api_config)


@pytest.fixture(scope="session")
def api_preflight(pytestconfig: pytest.Config) -> int:
    """Expose the status from the completed session probe without another request.

    Args:
        pytestconfig: The active pytest configuration.

    Returns:
        The HTTP status observed during preflight.
    """
    return pytestconfig.stash[_PREFLIGHT][1]
