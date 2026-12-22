"""Tests for Weather API client (OpenWeatherMap & WeatherAPI)."""

from __future__ import annotations

import httpx
import pytest

from external_integrations import (
    ConfigurationError,
    IntegrationConfig,
    UpstreamAPIError,
    ValidationError,
    WeatherClient,
    classify_weather_severity,
)


def test_openweathermap_success_and_severity() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "JFK"
        return httpx.Response(
            200,
            json={
                "name": "New York",
                "main": {"temp": 12.4, "feels_like": 10.1, "humidity": 88},
                "wind": {"speed": 21.5, "gust": 27.0},
                "visibility": 1500,
                "weather": [{"main": "Thunderstorm", "description": "heavy thunderstorm"}],
            },
        )

    cfg = IntegrationConfig(
        weather_provider="openweathermap",
        weather_api_key="owm_test_key",
        http_max_retries=0,
    )
    client = WeatherClient(cfg, transport=httpx.MockTransport(handler))
    try:
        weather = client.get_current_weather(location="JFK")
        assert weather.provider == "openweathermap"
        assert weather.temperature_c == 12.4
        assert weather.severity == "severe"
    finally:
        client.close()


def test_weatherapi_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["q"] == "51.47,-0.45"
        return httpx.Response(
            200,
            json={
                "location": {"name": "London Heathrow"},
                "current": {
                    "temp_c": 9.0,
                    "feelslike_c": 7.5,
                    "humidity": 80,
                    "wind_kph": 18.0,
                    "vis_km": 4.0,
                    "condition": {"text": "Light rain"},
                },
            },
        )

    cfg = IntegrationConfig(
        weather_provider="weatherapi",
        weather_api_key="wa_test_key",
        http_max_retries=0,
    )
    client = WeatherClient(cfg, transport=httpx.MockTransport(handler))
    try:
        weather = client.get_current_weather(lat=51.47, lon=-0.45)
        assert weather.provider == "weatherapi"
        assert weather.wind_speed_mps == 5.0
        assert weather.visibility_m == 4000
        assert weather.severity == "advisory"
    finally:
        client.close()


def test_weather_validation_configuration_and_missing_fields() -> None:
    client_no_key = WeatherClient(IntegrationConfig(weather_api_key=None))
    try:
        with pytest.raises(ValidationError):
            client_no_key.get_current_weather()
        with pytest.raises(ValidationError):
            client_no_key.get_current_weather(lat=99.0, lon=0.0)
        with pytest.raises(ConfigurationError):
            client_no_key.get_current_weather(location="LAX")
    finally:
        client_no_key.close()

    client_bad_payload = WeatherClient(
        IntegrationConfig(weather_api_key="k", http_max_retries=0),
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"main": {}})),
    )
    try:
        with pytest.raises(UpstreamAPIError):
            client_bad_payload.get_current_weather(location="LAX")
    finally:
        client_bad_payload.close()


def test_classify_weather_severity_levels() -> None:
    assert classify_weather_severity(condition="Clear", wind_speed_mps=3.0, visibility_m=10000) == "normal"
    assert classify_weather_severity(condition="Mist", wind_speed_mps=4.0, visibility_m=6000) == "advisory"
    assert classify_weather_severity(condition="Fog", wind_speed_mps=4.0, visibility_m=1200) == "warning"
    assert classify_weather_severity(condition="Clear", wind_speed_mps=22.0, visibility_m=5000) == "severe"
