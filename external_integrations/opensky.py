"""OpenSky Network client for live and mock aircraft state vectors."""

from __future__ import annotations

import time
from typing import Any

import httpx

from .config import IntegrationConfig
from .exceptions import UpstreamAPIError, ValidationError
from .http import BaseHTTPClient
from .models import FlightState, OpenSkyResponse


class OpenSkyClient:
    """Client for OpenSky Network ``/states/all`` endpoint."""

    def __init__(
        self,
        config: IntegrationConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or IntegrationConfig.from_env()
        self._http = BaseHTTPClient(
            provider="opensky",
            timeout_seconds=self.config.http_timeout_seconds,
            max_retries=self.config.http_max_retries,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def get_states(
        self,
        *,
        bbox: tuple[float, float, float, float] | None = None,
        icao24: list[str] | None = None,
    ) -> OpenSkyResponse:
        """Fetch aircraft state vectors, optionally filtered by bounding box or ICAO24.

        Args:
            bbox: ``(lamin, lomin, lamax, lomax)`` in decimal degrees.
            icao24: Optional list of 6-hex-character ICAO24 transponder addresses.
        """
        params: dict[str, Any] = {}
        if bbox is not None:
            lamin, lomin, lamax, lomax = bbox
            self._validate_bbox(lamin, lomin, lamax, lomax)
            params.update(
                {
                    "lamin": lamin,
                    "lomin": lomin,
                    "lamax": lamax,
                    "lomax": lomax,
                }
            )

        if icao24 is not None:
            cleaned = [addr.strip().lower() for addr in icao24 if addr and addr.strip()]
            if not cleaned:
                raise ValidationError(
                    "icao24 filter must contain at least one non-empty address",
                    provider="opensky",
                )
            params["icao24"] = cleaned

        if self.config.mock_mode:
            return self._mock_states(icao24=params.get("icao24"))

        auth: tuple[str, str] | None = None
        if self.config.opensky_username and self.config.opensky_password:
            auth = (self.config.opensky_username, self.config.opensky_password)

        payload = self._http.request_json(
            "GET",
            f"{self.config.opensky_base_url}/states/all",
            params=params or None,
            auth=auth,
        )
        return self._parse_states_payload(payload)

    @staticmethod
    def _validate_bbox(
        lamin: float, lomin: float, lamax: float, lomax: float
    ) -> None:
        if not (-90.0 <= lamin <= 90.0 and -90.0 <= lamax <= 90.0):
            raise ValidationError(
                "Latitude bounds must be between -90 and 90",
                provider="opensky",
            )
        if not (-180.0 <= lomin <= 180.0 and -180.0 <= lomax <= 180.0):
            raise ValidationError(
                "Longitude bounds must be between -180 and 180",
                provider="opensky",
            )
        if lamin >= lamax or lomin >= lomax:
            raise ValidationError(
                "Bounding box requires lamin < lamax and lomin < lomax",
                provider="opensky",
            )

    @staticmethod
    def _parse_states_payload(payload: dict[str, Any]) -> OpenSkyResponse:
        timestamp = payload.get("time")
        if not isinstance(timestamp, int):
            raise UpstreamAPIError(
                "opensky response missing integer 'time' field",
                provider="opensky",
                retryable=False,
            )

        raw_states = payload.get("states")
        if raw_states is None:
            return OpenSkyResponse(timestamp=timestamp, flights=[], total_count=0)
        if not isinstance(raw_states, list):
            raise UpstreamAPIError(
                "opensky response 'states' field must be a list or null",
                provider="opensky",
                retryable=False,
            )

        flights: list[FlightState] = []
        for row in raw_states:
            if not isinstance(row, list) or len(row) < 9 or not row[0]:
                continue
            callsign = row[1].strip() if isinstance(row[1], str) else None
            flights.append(
                FlightState(
                    icao24=str(row[0]).strip().lower(),
                    callsign=callsign or None,
                    origin_country=row[2] if isinstance(row[2], str) else None,
                    last_contact=row[4] if isinstance(row[4], int) else None,
                    longitude=float(row[5]) if isinstance(row[5], (int, float)) else None,
                    latitude=float(row[6]) if isinstance(row[6], (int, float)) else None,
                    baro_altitude_m=(
                        float(row[7]) if isinstance(row[7], (int, float)) else None
                    ),
                    on_ground=bool(row[8]),
                    velocity_mps=(
                        float(row[9])
                        if len(row) > 9 and isinstance(row[9], (int, float))
                        else None
                    ),
                    true_track_deg=(
                        float(row[10])
                        if len(row) > 10 and isinstance(row[10], (int, float))
                        else None
                    ),
                    vertical_rate_mps=(
                        float(row[11])
                        if len(row) > 11 and isinstance(row[11], (int, float))
                        else None
                    ),
                    squawk=(
                        str(row[14]).strip()
                        if len(row) > 14 and isinstance(row[14], str) and row[14].strip()
                        else None
                    ),
                )
            )

        return OpenSkyResponse(
            timestamp=timestamp,
            flights=flights,
            total_count=len(flights),
            source="opensky",
        )

    @staticmethod
    def _mock_states(icao24: list[str] | None = None) -> OpenSkyResponse:
        sample = [
            FlightState(
                icao24="a1b2c3",
                callsign="AERO101",
                origin_country="United States",
                longitude=-73.7781,
                latitude=40.6413,
                baro_altitude_m=0.0,
                velocity_mps=4.5,
                true_track_deg=135.0,
                on_ground=True,
                squawk="1200",
                last_contact=int(time.time()),
            ),
            FlightState(
                icao24="d4e5f6",
                callsign="AERO204",
                origin_country="United Kingdom",
                longitude=-73.8120,
                latitude=40.6650,
                baro_altitude_m=1420.0,
                velocity_mps=138.0,
                true_track_deg=220.0,
                on_ground=False,
                squawk="4321",
                last_contact=int(time.time()),
            ),
        ]
        if icao24:
            allowed = set(icao24)
            sample = [f for f in sample if f.icao24 in allowed]
        return OpenSkyResponse(
            timestamp=int(time.time()),
            flights=sample,
            total_count=len(sample),
            source="mock",
        )
