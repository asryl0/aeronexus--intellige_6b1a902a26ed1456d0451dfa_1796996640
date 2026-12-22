"""Tests for configuration loading, secret redaction, and HTTP retries."""

from __future__ import annotations

import httpx
import pytest

from external_integrations import (
    ExternalIntegrationsFacade,
    IntegrationConfig,
    UpstreamAPIError,
)
from external_integrations.http import BaseHTTPClient


def test_config_from_env_and_secret_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AERONEXUS_MOCK_MODE", "true")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_super_secret_123")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_super_secret_456")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1234567890")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "auth_secret_789")
    monkeypatch.setenv("TWILIO_FROM_NUMBER", "+15005550006")
    monkeypatch.setenv("WEATHER_API_KEY", "weather_secret_000")

    cfg = IntegrationConfig.from_env(load_dotenv_file=False)
    assert cfg.mock_mode is True
    rendered = repr(cfg)
    assert "gsk_super_secret_123" not in rendered
    assert "gem_super_secret_456" not in rendered
    assert "auth_secret_789" not in rendered
    assert "weather_secret_000" not in rendered

    with ExternalIntegrationsFacade(cfg) as facade:
        health = facade.health_summary()
        assert health["mock_mode"] is True
        assert health["llm"]["groq_configured"] is True
        assert health["llm"]["gemini_configured"] is True
        assert health["twilio"]["configured"] is True
        assert "gsk_super_secret_123" not in str(health)


def test_http_retries_on_503_then_succeeds() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] < 2:
            return httpx.Response(503, json={"message": "temporarily unavailable"})
        return httpx.Response(200, json={"ok": True})

    client = BaseHTTPClient(
        provider="test",
        max_retries=2,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(handler),
    )
    try:
        result = client.request_json("GET", "https://example.test/ping")
        assert result == {"ok": True}
        assert calls["count"] == 2
    finally:
        client.close()


def test_http_timeout_and_invalid_json_raise_upstream_error() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    timeout_client = BaseHTTPClient(
        provider="test",
        max_retries=1,
        backoff_base_seconds=0.0,
        transport=httpx.MockTransport(timeout_handler),
    )
    try:
        with pytest.raises(UpstreamAPIError) as exc_info:
            timeout_client.request_json("GET", "https://example.test/slow")
        assert exc_info.value.retryable is True
    finally:
        timeout_client.close()

    bad_json_client = BaseHTTPClient(
        provider="test",
        max_retries=0,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, text="<html>not json</html>")
        ),
    )
    try:
        with pytest.raises(UpstreamAPIError) as exc_info2:
            bad_json_client.request_json("GET", "https://example.test/html")
        assert "invalid JSON" in exc_info2.value.message
    finally:
        bad_json_client.close()
