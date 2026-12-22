"""Tests for OpenSky Network client."""

from __future__ import annotations

import httpx
import pytest

from external_integrations import (
    IntegrationConfig,
    OpenSkyClient,
    UpstreamAPIError,
    ValidationError,
)


def test_opensky_normal_parsing_and_malformed_row_skipping() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/states/all")
        return httpx.Response(
            200,
            json={
                "time": 1700000000,
                "states": [
                    [
                        "A1B2C3",
                        "AERO101 ",
                        "United States",
                        1700000000,
                        1700000000,
                        -73.7781,
                        40.6413,
                        1200.5,
                        False,
                        145.2,
                        90.0,
                        2.5,
                        None,
                        1250.0,
                        "1200",
                    ],
                    ["short_row"],
                ],
            },
        )

    client = OpenSkyClient(
        IntegrationConfig(http_max_retries=0),
        transport=httpx.MockTransport(handler),
    )
    try:
        res = client.get_states(bbox=(40.0, -74.5, 41.0, -73.0))
        assert res.timestamp == 1700000000
        assert res.total_count == 1
        assert res.flights[0].icao24 == "a1b2c3"
        assert res.flights[0].callsign == "AERO101"
        assert res.flights[0].squawk == "1200"
    finally:
        client.close()


def test_opensky_null_states_returns_empty_list() -> None:
    client = OpenSkyClient(
        IntegrationConfig(http_max_retries=0),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"time": 1700000100, "states": None})
        ),
    )
    try:
        res = client.get_states()
        assert res.total_count == 0
        assert res.flights == []
    finally:
        client.close()


def test_opensky_validation_and_upstream_errors() -> None:
    client = OpenSkyClient(
        IntegrationConfig(http_max_retries=0),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(500, json={"message": "server error"})
        ),
    )
    try:
        with pytest.raises(ValidationError):
            client.get_states(bbox=(45.0, -74.0, 40.0, -73.0))

        with pytest.raises(ValidationError):
            client.get_states(icao24=["  "])

        with pytest.raises(UpstreamAPIError):
            client.get_states()
    finally:
        client.close()


def test_opensky_mock_mode() -> None:
    client = OpenSkyClient(IntegrationConfig(mock_mode=True))
    try:
        res = client.get_states(icao24=["a1b2c3"])
        assert res.source == "mock"
        assert res.total_count == 1
        assert res.flights[0].icao24 == "a1b2c3"
    finally:
        client.close()
