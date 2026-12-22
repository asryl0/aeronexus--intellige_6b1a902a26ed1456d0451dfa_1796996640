"""Tests for Groq and Google Gemini LLM client."""

from __future__ import annotations

import httpx
import pytest

from external_integrations import (
    ConfigurationError,
    IntegrationConfig,
    LLMClient,
    UpstreamAPIError,
    ValidationError,
)


def test_groq_normal_and_json_mode() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer groq_key"
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [
                    {
                        "message": {"content": '{"gate": "B12", "delay_min": 15}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            },
        )

    cfg = IntegrationConfig(groq_api_key="groq_key", http_max_retries=0)
    client = LLMClient(cfg, transport=httpx.MockTransport(handler))
    try:
        parsed = client.generate_json([{"role": "user", "content": "Assign recovery gate"}])
        assert parsed == {"gate": "B12", "delay_min": 15}
    finally:
        client.close()


def test_gemini_normal_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == "gem_key"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": "Reassign flight to Gate C4."}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 6,
                    "totalTokenCount": 16,
                },
            },
        )

    cfg = IntegrationConfig(
        llm_primary_provider="gemini",
        gemini_api_key="gem_key",
        http_max_retries=0,
    )
    client = LLMClient(cfg, transport=httpx.MockTransport(handler))
    try:
        res = client.generate(
            [
                {"role": "system", "content": "You are an airport ops agent."},
                {"role": "user", "content": "Gate A1 is blocked."},
            ]
        )
        assert res.provider == "gemini"
        assert res.content == "Reassign flight to Gate C4."
        assert res.usage["total_tokens"] == 16
        assert res.fallback_used is False
    finally:
        client.close()


def test_llm_fallback_from_groq_to_gemini() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            return httpx.Response(503, json={"error": {"message": "overloaded"}})
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "Fallback Gemini response"}]}}
                ]
            },
        )

    cfg = IntegrationConfig(
        llm_primary_provider="groq",
        llm_enable_fallback=True,
        groq_api_key="groq_key",
        gemini_api_key="gem_key",
        http_max_retries=0,
    )
    client = LLMClient(cfg, transport=httpx.MockTransport(handler))
    try:
        res = client.generate([{"role": "user", "content": "Recover gate conflict"}])
        assert res.provider == "gemini"
        assert res.fallback_used is True
        assert res.content == "Fallback Gemini response"
    finally:
        client.close()


def test_llm_validation_and_error_cases() -> None:
    cfg = IntegrationConfig(groq_api_key=None, gemini_api_key=None, http_max_retries=0)
    client = LLMClient(cfg, transport=httpx.MockTransport(lambda _: httpx.Response(200, json={})))
    try:
        with pytest.raises(ValidationError):
            client.generate([])
        with pytest.raises(ValidationError):
            client.generate([{"role": "user", "content": "   "}])
        with pytest.raises(ValidationError):
            client.generate([{"role": "user", "content": "hi"}], provider="unknown")  # type: ignore[arg-type]
        with pytest.raises(ConfigurationError):
            client.generate([{"role": "user", "content": "hi"}])
    finally:
        client.close()

    bad_resp_client = LLMClient(
        IntegrationConfig(groq_api_key="k", llm_enable_fallback=False, http_max_retries=0),
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"choices": []})),
    )
    try:
        with pytest.raises(UpstreamAPIError):
            bad_resp_client.generate([{"role": "user", "content": "hi"}])
    finally:
        bad_resp_client.close()
