"""HTTP transport: authentication, timeouts and unwrapping of the response envelope.

The only place in the package that talks to ``requests``. Clients only get
the ``data`` part back and know nothing about HTTP.
"""

from __future__ import annotations

from typing import Any, BinaryIO

import requests

from ..errors import KieApiError

JsonObject = dict[str, Any]


class HttpTransport:
    """Performs authenticated JSON requests against a base URL."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout_seconds: float,
        session: requests.Session | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._session = session or requests.Session()
        self._session.headers["Authorization"] = f"Bearer {api_key}"

    def get(self, path: str, params: JsonObject | None = None) -> Any:
        response = self._session.get(self._url(path), params=params, timeout=self._timeout)
        return self._unwrap(response)

    def post_json(self, path: str, body: JsonObject) -> Any:
        response = self._session.post(self._url(path), json=body, timeout=self._timeout)
        return self._unwrap(response)

    def post_multipart(self, path: str, fields: JsonObject, file_name: str, file: BinaryIO) -> Any:
        response = self._session.post(
            self._url(path),
            data=fields,
            files={"file": (file_name, file)},
            timeout=self._timeout,
        )
        return self._unwrap(response)

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{path.lstrip('/')}"

    @staticmethod
    def _unwrap(response: requests.Response) -> Any:
        # Real HTTP errors (proxy, 5xx from the load balancer) first.
        response.raise_for_status()
        envelope = response.json()
        code = int(envelope.get("code", 0))
        if code != 200:
            raise KieApiError(code, str(envelope.get("msg", "")))
        return envelope.get("data")
