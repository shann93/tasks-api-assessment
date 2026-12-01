"""Load and validate environment-based settings for the development server."""

from dataclasses import dataclass
import os


HOST_ENV = "STUB_HOST"
PORT_ENV = "STUB_PORT"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
MIN_PORT = 1
MAX_PORT = 65535


@dataclass(frozen=True)
class ServerConfig:
    """Validated host and port settings for development server startup."""

    host: str
    port: int


def load_server_config() -> ServerConfig:
    """Read server settings from the current environment and validate them.

    Defaults apply only when variables are absent. Host address resolution and
    socket binding are left to the server; only blank hosts are rejected here.

    Returns:
        The host and port to use when starting the development server.

    Raises:
        ValueError: A supplied host is blank or a port is not an integer in the
            supported range. The message identifies the variable and value.
    """
    host = os.environ.get(HOST_ENV, DEFAULT_HOST)
    if not host.strip():
        raise ValueError(f"{HOST_ENV}={host!r}: expected a non-empty host name or IP address")

    raw_port = os.environ.get(PORT_ENV, str(DEFAULT_PORT))
    port_error = (
        f"{PORT_ENV}={raw_port!r}: expected an integer between {MIN_PORT} and {MAX_PORT}"
    )
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(port_error) from exc
    if not MIN_PORT <= port <= MAX_PORT:
        raise ValueError(port_error)

    return ServerConfig(host=host, port=port)
