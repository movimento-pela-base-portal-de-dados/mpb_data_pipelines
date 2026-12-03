"""Thin client for the CKAN action API (`/api/3/action/<action>`)."""

from pathlib import Path
from typing import Any

import httpx

from .constants import API_PATH, NOT_FOUND_ERROR, TIMEOUT_SECONDS, UPLOAD_FIELD, USER_AGENT


class CKANAPIError(Exception):
    """An action returned `success: false`."""

    def __init__(self, action: str, error: dict):
        self.action = action
        self.error = error
        super().__init__(f"{action}: {error}")

    @property
    def not_found(self) -> bool:
        return self.error.get("__type") == NOT_FOUND_ERROR


class CKANAPI:
    def __init__(
        self,
        url: str,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        headers = {"User-Agent": USER_AGENT}
        if api_key:
            headers["Authorization"] = api_key
        self._http = httpx.Client(
            base_url=url.rstrip("/") + API_PATH,
            headers=headers,
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def action(self, name: str, data: dict | None = None, upload: Path | None = None) -> Any:
        """Call an action and return its `result`.

        With `upload`, `data` is sent as a multipart form and the file goes in `upload`.
        """
        if upload is None:
            response = self._http.post(name, json=data or {})
        else:
            with upload.open("rb") as fh:
                response = self._http.post(
                    name, data=data or {}, files={UPLOAD_FIELD: (upload.name, fh)}
                )
        try:
            body = response.json()
        except ValueError:
            response.raise_for_status()
            raise
        if not body.get("success"):
            raise CKANAPIError(name, body.get("error") or {"message": response.text})
        return body["result"]
