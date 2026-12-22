"""Tests for Twilio SMS/WhatsApp passenger notification client."""

from __future__ import annotations

import httpx
import pytest

from external_integrations import (
    ConfigurationError,
    IntegrationConfig,
    TwilioClient,
    UpstreamAPIError,
    ValidationError,
)
from external_integrations.twilio_client import mask_phone_number


def test_twilio_send_sms_and_whatsapp() -> None:
    seen_bodies: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(request.content.decode("utf-8"))
        return httpx.Response(201, json={"sid": "SM1234567890", "status": "queued"})

    cfg = IntegrationConfig(
        twilio_account_sid="AC123",
        twilio_auth_token="tok123",
        twilio_from_number="+15005550006",
        http_max_retries=0,
    )
    client = TwilioClient(cfg, transport=httpx.MockTransport(handler))
    try:
        res = client.send_sms(
            to_number="+14155552671",
            body="Flight AERO101 moved to Gate B4.",
        )
        assert res.message_sid == "SM1234567890"
        assert res.status == "queued"
        assert res.to_masked == "********2671"
        assert "1415555" not in res.to_masked

        wa_res = client.send_sms(
            to_number="+14155552671",
            body="Boarding starts in 15 mins.",
            channel="whatsapp",
        )
        assert wa_res.metadata["channel"] == "whatsapp"
        assert "whatsapp%3A%2B14155552671" in seen_bodies[1]
    finally:
        client.close()


def test_twilio_validation_config_and_upstream_errors() -> None:
    client = TwilioClient(
        IntegrationConfig(http_max_retries=0),
        transport=httpx.MockTransport(lambda _: httpx.Response(400, json={"message": "invalid"})),
    )
    try:
        with pytest.raises(ValidationError):
            client.send_sms(to_number="4155552671", body="hello")
        with pytest.raises(ValidationError):
            client.send_sms(to_number="+14155552671", body="  ")
        with pytest.raises(ValidationError):
            client.send_sms(to_number="+14155552671", body="hi", channel="email")
        with pytest.raises(ConfigurationError):
            client.send_sms(to_number="+14155552671", body="hello")
    finally:
        client.close()

    client_upstream = TwilioClient(
        IntegrationConfig(
            twilio_account_sid="AC123",
            twilio_auth_token="tok123",
            twilio_from_number="+15005550006",
            http_max_retries=0,
        ),
        transport=httpx.MockTransport(lambda _: httpx.Response(400, json={"message": "unverified"})),
    )
    try:
        with pytest.raises(UpstreamAPIError):
            client_upstream.send_sms(to_number="+14155552671", body="hello")
    finally:
        client_upstream.close()


def test_mask_phone_number_and_mock_mode() -> None:
    assert mask_phone_number("+14155552671") == "********2671"
    assert mask_phone_number("1234") == "****"

    client = TwilioClient(IntegrationConfig(mock_mode=True))
    try:
        res = client.send_sms(to_number="+14155552671", body="Test mock SMS")
        assert res.provider == "mock"
        assert res.message_sid.startswith("SM_MOCK_")
    finally:
        client.close()
