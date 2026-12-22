"""Shared HTTP transport helper with retries, timeouts, and error normalization."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .exceptions import UpstreamAPIError

logger = logging.getLogger("aeronexus.external_integrations.http")

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


class BaseHTTPClient:
    """Thin wrapper around ``httpx.Client`` for uniform retries and error mapping."""

    def __init__(
        self,
        *,
        provider: str,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.25,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider = provider
        self.max_retries = max(0, max_retries)
        self.backoff_base_seconds = max(0.0, backoff_base_seconds)
        self._client = httpx.Client(
            timeout=timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def request_json(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        form_data: dict[str, Any] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        """Execute an HTTP request and return a parsed JSON object."""
        last_error: UpstreamAPIError | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.request(
                    method=method,
                    url=url,
                    params=params,
                    headers=headers,
                    json=json_body,
                    data=form_data,
                    auth=auth,
                )
            except httpx.TimeoutException as exc:
                last_error = UpstreamAPIError(
                    f"{self.provider} request timed out",
                    provider=self.provider,
                    retryable=True,
                    details={"error_type": type(exc).__name__},
                )
                if attempt < self.max_retries:
                    self._sleep(attempt)
                    continue
                raise last_error from exc
            except httpx.HTTPError as exc:
                last_error = UpstreamAPIError(
                    f"{self.provider} network error: {type(exc).__name__}",
                    provider=self.provider,
                    retryable=True,
                    details={"error_type": type(exc).__name__},
                )
                if attempt < self.max_retries:
                    self._sleep(attempt)
                    continue
                raise last_error from exc

            if response.status_code >= 400:
                retryable = response.status_code in RETRYABLE_STATUS_CODES
                err_msg = self._extract_error_message(response)
                last_error = UpstreamAPIError(
                    f"{self.provider} returned HTTP {response.status_code}: {err_msg}",
                    provider=self.provider,
                    status_code=response.status_code,
                    retryable=retryable,
                )
                if retryable and attempt < self.max_retries:
                    logger.warning(
                        "Retrying %s request after HTTP %s (attempt %s/%s)",
                        self.provider,
                        response.status_code,
                        attempt + 1,
                        self.max_retries,
                    )
                    self._sleep(attempt)
                    continue
                raise last_error

            try:
                payload = response.json()
            except ValueError as exc:
                raise UpstreamAPIError(
                    f"{self.provider} returned invalid JSON",
                    provider=self.provider,
                    status_code=response.status_code,
                    retryable=False,
                ) from exc

            if not isinstance(payload, dict):
                raise UpstreamAPIError(
                    f"{self.provider} returned unexpected JSON type: {type(payload).__name__}",
                    provider=self.provider,
                    status_code=response.status_code,
                    retryable=False,
                )
            return payload

        assert last_error is not None
        raise last_error

    def _sleep(self, attempt: int) -> None:
        if self.backoff_base_seconds > 0:
            time.sleep(self.backoff_base_seconds * (2**attempt))

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            data = response.json()
            if isinstance(data, dict):
                for key in ("message", "error", "detail"):
                    val = data.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()[:200]
                    if isinstance(val, dict) and isinstance(val.get("message"), str):
                        return val["message"].strip()[:200]
        except ValueError:
            pass
        text = response.text.strip()
        return text[:200] if text else "request failed"
