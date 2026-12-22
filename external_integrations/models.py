"""Normalized Pydantic data models for cross-module AeroNexus integration."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FlightState(BaseModel):
    """Normalized aircraft state vector from OpenSky Network."""

    icao24: str
    callsign: str | None = None
    origin_country: str | None = None
    longitude: float | None = None
    latitude: float | None = None
    baro_altitude_m: float | None = None
    velocity_mps: float | None = None
    true_track_deg: float | None = None
    vertical_rate_mps: float | None = None
    on_ground: bool = False
    squawk: str | None = None
    last_contact: int | None = None


class OpenSkyResponse(BaseModel):
    """Normalized OpenSky state vector query result."""

    timestamp: int
    flights: list[FlightState] = Field(default_factory=list)
    total_count: int = 0
    source: Literal["opensky", "mock"] = "opensky"


class WeatherCondition(BaseModel):
    """Normalized airport weather observation with operational severity."""

    location: str
    provider: Literal["openweathermap", "weatherapi", "mock"]
    temperature_c: float
    feels_like_c: float | None = None
    humidity_pct: int | None = None
    wind_speed_mps: float = 0.0
    wind_gust_mps: float | None = None
    visibility_m: int | None = None
    condition: str
    description: str = ""
    severity: Literal["normal", "advisory", "warning", "severe"] = "normal"
    observed_at: str = Field(default_factory=utc_now_iso)


class LLMMessage(BaseModel):
    """Single chat message for Groq/Gemini LLM requests."""

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class LLMResponse(BaseModel):
    """Normalized LLM completion response."""

    provider: Literal["groq", "gemini", "mock"]
    model: str
    content: str
    finish_reason: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    fallback_used: bool = False


class SMSNotificationResult(BaseModel):
    """Normalized passenger SMS/WhatsApp notification result from Twilio."""

    message_sid: str
    status: str
    to_masked: str
    from_number: str
    provider: Literal["twilio", "mock"] = "twilio"
    created_at: str = Field(default_factory=utc_now_iso)
    raw_error_code: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
