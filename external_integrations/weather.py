"""Weather API client supporting OpenWeatherMap and WeatherAPI."""

from __future__ import annotations

from typing import Any, Literal

import httpx

from .config import IntegrationConfig
from .exceptions import ConfigurationError, UpstreamAPIError, ValidationError
from .http import BaseHTTPClient
from .models import WeatherCondition

SUPPORTED_WEATHER_PROVIDERS = {"openweathermap", "weatherapi"}


def classify_weather_severity(
    *,
    condition: str,
    wind_speed_mps: float,
    visibility_m: int | None,
) -> Literal["normal", "advisory", "warning", "severe"]:
    """Map meteorological readings to airport operational severity."""
    cond = condition.strip().lower()
    if any(k in cond for k in ("thunderstorm", "tornado", "hurricane", "blizzard")):
        return "severe"
    if wind_speed_mps >= 20.0 or (visibility_m is not None and visibility_m < 800):
        return "severe"
    if any(k in cond for k in ("snow", "fog", "squall", "ice", "hail", "heavy rain")):
        return "warning"
    if wind_speed_mps >= 13.0 or (visibility_m is not None and visibility_m < 2500):
        return "warning"
    if any(k in cond for k in ("rain", "drizzle", "mist", "haze")):
        return "advisory"
    if wind_speed_mps >= 8.0 or (visibility_m is not None and visibility_m < 5000):
        return "advisory"
    return "normal"


class WeatherClient:
    """Normalized weather client for airport operations."""

    def __init__(
        self,
        config: IntegrationConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or IntegrationConfig.from_env()
        self._http = BaseHTTPClient(
            provider=self.config.weather_provider or "weather",
            timeout_seconds=self.config.http_timeout_seconds,
            max_retries=self.config.http_max_retries,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def get_current_weather(
        self,
        *,
        location: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
    ) -> WeatherCondition:
        """Fetch current weather by city/airport query or coordinates."""
        has_coords = lat is not None or lon is not None
        if has_coords:
            if lat is None or lon is None:
                raise ValidationError(
                    "Both lat and lon must be provided together",
                    provider="weather",
                )
            if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
                raise ValidationError(
                    "Invalid latitude/longitude coordinates",
                    provider="weather",
                )
            label = location.strip() if location and location.strip() else f"{lat},{lon}"
        elif location and location.strip():
            label = location.strip()
        else:
            raise ValidationError(
                "Provide either a non-empty location or lat/lon coordinates",
                provider="weather",
            )

        if self.config.mock_mode:
            return WeatherCondition(
                location=label,
                provider="mock",
                temperature_c=18.5,
                feels_like_c=18.0,
                humidity_pct=62,
                wind_speed_mps=6.2,
                wind_gust_mps=9.0,
                visibility_m=10000,
                condition="Clear",
                description="clear sky (mock)",
                severity="normal",
            )

        provider = self.config.weather_provider
        if provider not in SUPPORTED_WEATHER_PROVIDERS:
            raise ConfigurationError(
                f"Unsupported weather provider '{provider}'. Expected one of: {sorted(SUPPORTED_WEATHER_PROVIDERS)}",
                provider="weather",
            )
        if not self.config.weather_api_key:
            raise ConfigurationError(
                "WEATHER_API_KEY (or OPENWEATHERMAP_API_KEY) is not configured",
                provider=provider,
            )

        if provider == "openweathermap":
            return self._fetch_openweathermap(label=label, lat=lat, lon=lon)
        return self._fetch_weatherapi(label=label, lat=lat, lon=lon)

    def _fetch_openweathermap(
        self, *, label: str, lat: float | None, lon: float | None
    ) -> WeatherCondition:
        params: dict[str, Any] = {
            "appid": self.config.weather_api_key,
            "units": "metric",
        }
        if lat is not None and lon is not None:
            params["lat"] = lat
            params["lon"] = lon
        else:
            params["q"] = label

        data = self._http.request_json(
            "GET",
            f"{self.config.openweathermap_base_url}/weather",
            params=params,
        )
        main = data.get("main")
        if not isinstance(main, dict) or "temp" not in main:
            raise UpstreamAPIError(
                "openweathermap response missing 'main.temp'",
                provider="openweathermap",
                retryable=False,
            )
        weather_list = data.get("weather") or []
        first_weather = weather_list[0] if isinstance(weather_list, list) and weather_list else {}
        wind = data.get("wind") if isinstance(data.get("wind"), dict) else {}

        condition = str(first_weather.get("main") or "Unknown")
        description = str(first_weather.get("description") or "")
        wind_speed = float(wind.get("speed") or 0.0)
        visibility = (
            int(data["visibility"])
            if isinstance(data.get("visibility"), (int, float))
            else None
        )

        return WeatherCondition(
            location=str(data.get("name") or label),
            provider="openweathermap",
            temperature_c=float(main["temp"]),
            feels_like_c=(
                float(main["feels_like"])
                if isinstance(main.get("feels_like"), (int, float))
                else None
            ),
            humidity_pct=(
                int(main["humidity"])
                if isinstance(main.get("humidity"), (int, float))
                else None
            ),
            wind_speed_mps=wind_speed,
            wind_gust_mps=(
                float(wind["gust"])
                if isinstance(wind.get("gust"), (int, float))
                else None
            ),
            visibility_m=visibility,
            condition=condition,
            description=description,
            severity=classify_weather_severity(
                condition=f"{condition} {description}",
                wind_speed_mps=wind_speed,
                visibility_m=visibility,
            ),
        )

    def _fetch_weatherapi(
        self, *, label: str, lat: float | None, lon: float | None
    ) -> WeatherCondition:
        query = f"{lat},{lon}" if (lat is not None and lon is not None) else label
        data = self._http.request_json(
            "GET",
            f"{self.config.weatherapi_base_url}/current.json",
            params={"key": self.config.weather_api_key, "q": query},
        )
        current = data.get("current")
        if not isinstance(current, dict) or "temp_c" not in current:
            raise UpstreamAPIError(
                "weatherapi response missing 'current.temp_c'",
                provider="weatherapi",
                retryable=False,
            )
        loc = data.get("location") if isinstance(data.get("location"), dict) else {}
        cond_obj = (
            current.get("condition")
            if isinstance(current.get("condition"), dict)
            else {}
        )
        condition = str(cond_obj.get("text") or "Unknown")
        wind_kph = float(current.get("wind_kph") or 0.0)
        wind_mps = round(wind_kph / 3.6, 2)
        gust_kph = current.get("gust_kph")
        gust_mps = round(float(gust_kph) / 3.6, 2) if isinstance(gust_kph, (int, float)) else None
        vis_km = current.get("vis_km")
        visibility_m = int(float(vis_km) * 1000) if isinstance(vis_km, (int, float)) else None

        return WeatherCondition(
            location=str(loc.get("name") or label),
            provider="weatherapi",
            temperature_c=float(current["temp_c"]),
            feels_like_c=(
                float(current["feelslike_c"])
                if isinstance(current.get("feelslike_c"), (int, float))
                else None
            ),
            humidity_pct=(
                int(current["humidity"])
                if isinstance(current.get("humidity"), (int, float))
                else None
            ),
            wind_speed_mps=wind_mps,
            wind_gust_mps=gust_mps,
            visibility_m=visibility_m,
            condition=condition,
            description=condition,
            severity=classify_weather_severity(
                condition=condition,
                wind_speed_mps=wind_mps,
                visibility_m=visibility_m,
            ),
        )
