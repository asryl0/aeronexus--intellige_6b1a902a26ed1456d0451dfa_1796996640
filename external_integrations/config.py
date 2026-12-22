"""Environment-based configuration for AeroNexus external integrations."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional dependency
    load_dotenv = None


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


@dataclass(frozen=True)
class IntegrationConfig:
    """Central configuration loaded from environment variables.

    Secrets are marked ``repr=False`` so they are never accidentally logged.
    """

    mock_mode: bool = False
    http_timeout_seconds: float = 10.0
    http_max_retries: int = 2

    # OpenSky Network
    opensky_base_url: str = "https://opensky-network.org/api"
    opensky_username: str | None = None
    opensky_password: str | None = field(default=None, repr=False)

    # Weather (OpenWeatherMap or WeatherAPI)
    weather_provider: str = "openweathermap"
    weather_api_key: str | None = field(default=None, repr=False)
    openweathermap_base_url: str = "https://api.openweathermap.org/data/2.5"
    weatherapi_base_url: str = "https://api.weatherapi.com/v1"

    # LLM (Groq & Google Gemini)
    llm_primary_provider: str = "groq"
    llm_enable_fallback: bool = True
    groq_api_key: str | None = field(default=None, repr=False)
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_default_model: str = "llama-3.3-70b-versatile"
    gemini_api_key: str | None = field(default=None, repr=False)
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_default_model: str = "gemini-2.5-flash"

    # Twilio
    twilio_account_sid: str | None = field(default=None, repr=False)
    twilio_auth_token: str | None = field(default=None, repr=False)
    twilio_from_number: str | None = None
    twilio_base_url: str = "https://api.twilio.com/2010-04-01"

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> IntegrationConfig:
        """Build configuration from process environment (and optional .env)."""
        if load_dotenv_file and load_dotenv is not None:
            load_dotenv(override=False)

        return cls(
            mock_mode=_env_bool("AERONEXUS_MOCK_MODE", False),
            http_timeout_seconds=_env_float("AERONEXUS_HTTP_TIMEOUT", 10.0),
            http_max_retries=_env_int("AERONEXUS_HTTP_MAX_RETRIES", 2),
            opensky_base_url=os.getenv(
                "OPENSKY_BASE_URL", "https://opensky-network.org/api"
            ).rstrip("/"),
            opensky_username=os.getenv("OPENSKY_USERNAME") or None,
            opensky_password=os.getenv("OPENSKY_PASSWORD") or None,
            weather_provider=os.getenv("WEATHER_PROVIDER", "openweathermap")
            .strip()
            .lower(),
            weather_api_key=os.getenv("WEATHER_API_KEY")
            or os.getenv("OPENWEATHERMAP_API_KEY")
            or None,
            openweathermap_base_url=os.getenv(
                "OPENWEATHERMAP_BASE_URL",
                "https://api.openweathermap.org/data/2.5",
            ).rstrip("/"),
            weatherapi_base_url=os.getenv(
                "WEATHERAPI_BASE_URL", "https://api.weatherapi.com/v1"
            ).rstrip("/"),
            llm_primary_provider=os.getenv("LLM_PRIMARY_PROVIDER", "groq")
            .strip()
            .lower(),
            llm_enable_fallback=_env_bool("LLM_ENABLE_FALLBACK", True),
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            groq_base_url=os.getenv(
                "GROQ_BASE_URL", "https://api.groq.com/openai/v1"
            ).rstrip("/"),
            groq_default_model=os.getenv(
                "GROQ_DEFAULT_MODEL", "llama-3.3-70b-versatile"
            ),
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gemini_base_url=os.getenv(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta",
            ).rstrip("/"),
            gemini_default_model=os.getenv(
                "GEMINI_DEFAULT_MODEL", "gemini-2.5-flash"
            ),
            twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID") or None,
            twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN") or None,
            twilio_from_number=os.getenv("TWILIO_FROM_NUMBER") or None,
            twilio_base_url=os.getenv(
                "TWILIO_BASE_URL", "https://api.twilio.com/2010-04-01"
            ).rstrip("/"),
        )
