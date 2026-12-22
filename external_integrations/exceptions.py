"""Typed exceptions for the AeroNexus External API Integrations module."""

from __future__ import annotations

from typing import Any


class IntegrationError(Exception):
    """Base exception for all external integration failures."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        code: str = "integration_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.code = code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": self.code,
            "provider": self.provider,
            "message": self.message,
            "details": self.details,
        }


class ConfigurationError(IntegrationError):
    """Raised when required configuration or credentials are missing or invalid."""

    def __init__(self, message: str, *, provider: str | None = None) -> None:
        super().__init__(message, provider=provider, code="configuration_error")


class ValidationError(IntegrationError):
    """Raised when caller inputs fail validation before calling an external API."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message, provider=provider, code="validation_error", details=details
        )


class UpstreamAPIError(IntegrationError):
    """Raised when an external API returns an error status or invalid payload."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged_details = dict(details or {})
        if status_code is not None:
            merged_details["status_code"] = status_code
        super().__init__(
            message,
            provider=provider,
            code="upstream_api_error",
            details=merged_details,
        )
        self.status_code = status_code
        self.retryable = retryable
