"""Isolated integration facade for AeroNexus Flask backend and LangGraph agents."""

from __future__ import annotations

from typing import Any

import httpx

from .config import IntegrationConfig
from .llm import LLMClient
from .opensky import OpenSkyClient
from .twilio_client import TwilioClient
from .weather import WeatherClient


class ExternalIntegrationsFacade:
    """Single dependency-injectable entry point for all external API clients."""

    def __init__(
        self,
        config: IntegrationConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or IntegrationConfig.from_env()
        self.opensky = OpenSkyClient(self.config, transport=transport)
        self.weather = WeatherClient(self.config, transport=transport)
        self.llm = LLMClient(self.config, transport=transport)
        self.twilio = TwilioClient(self.config, transport=transport)

    def close(self) -> None:
        self.opensky.close()
        self.weather.close()
        self.llm.close()
        self.twilio.close()

    def __enter__(self) -> ExternalIntegrationsFacade:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def health_summary(self) -> dict[str, Any]:
        """Return non-sensitive readiness status for each external provider."""
        return {
            "mock_mode": self.config.mock_mode,
            "opensky": {
                "configured": True,
                "authenticated": bool(
                    self.config.opensky_username and self.config.opensky_password
                ),
            },
            "weather": {
                "provider": self.config.weather_provider,
                "configured": bool(self.config.weather_api_key),
            },
            "llm": {
                "primary_provider": self.config.llm_primary_provider,
                "fallback_enabled": self.config.llm_enable_fallback,
                "groq_configured": bool(self.config.groq_api_key),
                "gemini_configured": bool(self.config.gemini_api_key),
            },
            "twilio": {
                "configured": bool(
                    self.config.twilio_account_sid
                    and self.config.twilio_auth_token
                    and self.config.twilio_from_number
                ),
            },
        }
