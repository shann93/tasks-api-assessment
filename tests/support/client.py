"""Send GraphQL and raw HTTP requests without asserting response behavior."""

from collections.abc import Mapping
from dataclasses import dataclass

import requests
from requests.structures import CaseInsensitiveDict

from .config import ApiConfig


_OMITTED = object()


class TransportError(RuntimeError):
    """The request could not produce an HTTP response."""


@dataclass(frozen=True)
class ApiClient:
    """A stateless HTTP client for one configured endpoint."""

    config: ApiConfig

    def execute(
        self,
        document: str,
        *,
        token: str | None,
        variables: object = _OMITTED,
        headers: Mapping[str, str] | None = None,
    ) -> requests.Response:
        """Send a GraphQL document with variables exactly as supplied.

        Args:
            document: The GraphQL source, including intentionally invalid source.
            token: Bearer token, or None to use only the supplied headers.
            variables: The variables value. Omission leaves the envelope key absent.
            headers: Extra headers, including an optional Content-Type override.

        Returns:
            The original HTTP response regardless of status or GraphQL errors.

        Raises:
            TransportError: Requests could not send the request or read its response.
        """
        payload: dict[str, object] = {"query": document}
        if variables is not _OMITTED:
            payload["variables"] = variables
        return self._post(token=token, headers=headers, payload=payload)

    def post_raw(
        self,
        body: str | bytes,
        *,
        token: str | None,
        headers: Mapping[str, str] | None = None,
    ) -> requests.Response:
        """Send a raw body without JSON encoding or a default Content-Type.

        Args:
            body: The request body, such as malformed JSON.
            token: Bearer token, or None to use only the supplied headers.
            headers: Request headers, including Content-Type when needed.

        Returns:
            The original HTTP response.

        Raises:
            TransportError: Requests could not send the request or read its response.
        """
        return self._post(token=token, headers=headers, body=body)

    def _post(
        self,
        *,
        token: str | None,
        headers: Mapping[str, str] | None,
        body: str | bytes | None = None,
        payload: dict[str, object] | None = None,
    ) -> requests.Response:
        """Send one request using a fresh session.

        Args:
            token: An explicit Bearer token, which takes precedence over headers.
            headers: Headers to copy for this request.
            body: Raw request content, if applicable.
            payload: JSON envelope, if applicable.

        Returns:
            The original response with status, headers, and body available.

        Raises:
            TransportError: The request failed before returning a usable response.
        """
        request_headers = CaseInsensitiveDict(headers or {})
        if token is not None:
            request_headers["Authorization"] = f"Bearer {token}"
        endpoint = self.config.endpoint
        try:
            with requests.Session() as session:
                # Exclude implicit netrc credentials and proxy environment settings.
                session.trust_env = False
                return session.post(
                    endpoint,
                    headers=request_headers,
                    data=body,
                    json=payload,
                    timeout=self.config.timeout,
                    allow_redirects=False,
                )
        except requests.Timeout:
            reason = f"request timed out with a {self.config.timeout:g}s timeout"
        except requests.ConnectionError as exc:
            # Requests' connection detail includes the socket or DNS failure.
            reason = f"{type(exc).__name__}: {exc}"
        except requests.RequestException as exc:
            # Some request errors embed headers or body contents in their text.
            reason = type(exc).__name__
        raise TransportError(f"POST {endpoint} failed: {reason}")
