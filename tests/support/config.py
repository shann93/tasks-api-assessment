"""Load independent API test configuration from the environment."""

import math
import os
from dataclasses import dataclass
from urllib.parse import urlsplit


BASE_URL_ENV = "BASE_URL"
REQUEST_TIMEOUT_ENV = "REQUEST_TIMEOUT"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_REQUEST_TIMEOUT = 10.0
GRAPHQL_PATH = "/graphql"


@dataclass(frozen=True)
class ApiConfig:
    """Normalized service URL and per-request timeout in seconds."""

    base_url: str
    timeout: float

    @property
    def endpoint(self) -> str:
        """Derive the GraphQL endpoint from the service base URL.

        Returns:
            The absolute URL used for GraphQL requests.
        """
        return self.base_url + GRAPHQL_PATH


def load_config() -> ApiConfig:
    """Read and validate the settings for the current test run.

    Returns:
        The normalized base URL and finite positive timeout.

    Raises:
        ValueError: An environment override has an invalid URL or timeout.
    """
    base_url = os.environ.get(BASE_URL_ENV, DEFAULT_BASE_URL)
    url_help = (
        f"{BASE_URL_ENV} must be an absolute HTTP(S) service URL, such as "
        f"{DEFAULT_BASE_URL}, without /graphql, credentials, query, or fragment."
    )
    try:
        url = urlsplit(base_url)
        port = url.port
    except ValueError:
        raise ValueError(url_help) from None
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.netloc.endswith(":")
        or port == 0
        or "?" in base_url
        or "#" in base_url
        or "\\" in base_url
        or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in base_url)
        or url.path.rstrip("/").lower().endswith(GRAPHQL_PATH)
    ):
        raise ValueError(url_help)

    raw_timeout = os.environ.get(REQUEST_TIMEOUT_ENV, str(DEFAULT_REQUEST_TIMEOUT))
    timeout_help = f"{REQUEST_TIMEOUT_ENV}={raw_timeout!r} must be a finite number of seconds greater than zero."
    try:
        timeout = float(raw_timeout)
    except ValueError:
        raise ValueError(timeout_help) from None
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(timeout_help)
    return ApiConfig(base_url.rstrip("/"), timeout)
