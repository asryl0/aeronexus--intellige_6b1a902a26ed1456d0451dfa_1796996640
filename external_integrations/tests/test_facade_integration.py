"""End-to-end integration tests for ExternalIntegrationsFacade."""

from __future__ import annotations

import httpx

from external_integrations import ExternalIntegrationsFacade, IntegrationConfig


def test_facade_mock_mode_end_to_end_flow() -> None:
    cfg = IntegrationConfig(mock_mode=True)
    with ExternalIntegrationsFacade(cfg) as facade:
        flights = facade.opensky.get_states()
        weather = facade.weather.get_current_weather(location="JFK")
        recovery = facade.llm.generate_json(
            [
                {
                    "role": "user",
                    "content": f"Flights={flights.total_count}, Weather={weather.severity}",
                }
            ]
        )
        sms = facade.twilio.send_sms(
            to_number="+14155552671",
            body=f"Action: {recovery['action']}",
        )

        assert flights.total_count == 2
        assert weather.provider == "mock"
        assert recovery["action"] == "reassign_gate"
        assert sms.provider == "mock"


def test_facade_routed_http_end_to_end_flow() -> None:
    def router(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "opensky-network.org" in url:
            return httpx.Response(200, json={"time": 1700000000, "states": []})
        if "openweathermap.org" in url:
            return httpx.Response(
                200,
                json={
                    "name": "JFK",
                    "main": {"temp": 15.0},
                    "wind": {"speed": 14.0},
                    "visibility": 2000,
                    "weather": [{"main": "Fog", "description": "dense fog"}],
                },
            )
        if "groq.com" in url:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": "Hold departures 20 minutes."}}
                    ]
                },
            )
        if "twilio.com" in url:
            return httpx.Response(201, json={"sid": "SM_E2E_1", "status": "sent"})
        return httpx.Response(404, json={"message": "unknown host"})

    cfg = IntegrationConfig(
        weather_api_key="owm_key",
        groq_api_key="groq_key",
        twilio_account_sid="AC_TEST",
        twilio_auth_token="TOK_TEST",
        twilio_from_number="+15005550006",
        http_max_retries=0,
    )
    with ExternalIntegrationsFacade(cfg, transport=httpx.MockTransport(router)) as facade:
        flights = facade.opensky.get_states()
        weather = facade.weather.get_current_weather(location="JFK")
        llm_res = facade.llm.generate(
            [{"role": "user", "content": f"Weather severity: {weather.severity}"}]
        )
        sms_res = facade.twilio.send_sms(
            to_number="+14155552671", body=llm_res.content
        )

        assert flights.total_count == 0
        assert weather.severity == "warning"
        assert llm_res.content == "Hold departures 20 minutes."
        assert sms_res.message_sid == "SM_E2E_1"
