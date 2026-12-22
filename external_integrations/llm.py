"""Unified Groq and Google Gemini LLM client with automatic fallback."""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

import httpx

from .config import IntegrationConfig
from .exceptions import ConfigurationError, UpstreamAPIError, ValidationError
from .http import BaseHTTPClient
from .models import LLMMessage, LLMResponse

logger = logging.getLogger("aeronexus.external_integrations.llm")

SUPPORTED_LLM_PROVIDERS = {"groq", "gemini"}


class LLMClient:
    """Unified chat completion client for Groq and Google Gemini."""

    def __init__(
        self,
        config: IntegrationConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or IntegrationConfig.from_env()
        self._groq_http = BaseHTTPClient(
            provider="groq",
            timeout_seconds=self.config.http_timeout_seconds,
            max_retries=self.config.http_max_retries,
            transport=transport,
        )
        self._gemini_http = BaseHTTPClient(
            provider="gemini",
            timeout_seconds=self.config.http_timeout_seconds,
            max_retries=self.config.http_max_retries,
            transport=transport,
        )

    def close(self) -> None:
        self._groq_http.close()
        self._gemini_http.close()

    def generate(
        self,
        messages: list[LLMMessage] | list[dict[str, str]],
        *,
        provider: Literal["groq", "gemini"] | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Generate a completion using the primary provider with optional fallback."""
        normalized_messages = self._validate_messages(messages)
        if not (0.0 <= temperature <= 2.0):
            raise ValidationError("temperature must be between 0.0 and 2.0", provider="llm")
        if max_tokens <= 0:
            raise ValidationError("max_tokens must be positive", provider="llm")

        if self.config.mock_mode:
            return self._mock_response(normalized_messages, json_mode=json_mode)

        chosen = (provider or self.config.llm_primary_provider).strip().lower()
        if chosen not in SUPPORTED_LLM_PROVIDERS:
            raise ValidationError(
                f"Unsupported LLM provider '{chosen}'. Expected 'groq' or 'gemini'",
                provider="llm",
            )

        secondary = "gemini" if chosen == "groq" else "groq"
        try:
            return self._call_provider(
                chosen,
                normalized_messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                fallback_used=False,
            )
        except (UpstreamAPIError, ConfigurationError) as primary_err:
            can_fallback = (
                provider is None
                and self.config.llm_enable_fallback
                and self._has_key(secondary)
            )
            if not can_fallback:
                raise
            logger.warning(
                "Primary LLM provider '%s' failed (%s); falling back to '%s'",
                chosen,
                primary_err.message,
                secondary,
            )
            return self._call_provider(
                secondary,
                normalized_messages,
                model=None,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                fallback_used=True,
            )

    def generate_json(
        self,
        messages: list[LLMMessage] | list[dict[str, str]],
        *,
        provider: Literal["groq", "gemini"] | None = None,
        model: str | None = None,
        temperature: float = 0.1,
        max_tokens: int = 1024,
    ) -> dict[str, Any]:
        """Generate and parse a JSON object response from the LLM."""
        res = self.generate(
            messages,
            provider=provider,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=True,
        )
        raw = res.content.strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if len(lines) >= 3:
                raw = "\n".join(lines[1:-1]).strip()
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise UpstreamAPIError(
                f"{res.provider} returned invalid JSON content",
                provider=res.provider,
                retryable=False,
            ) from exc
        if not isinstance(parsed, dict):
            raise UpstreamAPIError(
                f"{res.provider} JSON response must be an object",
                provider=res.provider,
                retryable=False,
            )
        return parsed

    def _has_key(self, provider: str) -> bool:
        if provider == "groq":
            return bool(self.config.groq_api_key)
        if provider == "gemini":
            return bool(self.config.gemini_api_key)
        return False

    @staticmethod
    def _validate_messages(
        messages: list[LLMMessage] | list[dict[str, str]],
    ) -> list[LLMMessage]:
        if not messages:
            raise ValidationError("messages must not be empty", provider="llm")
        normalized: list[LLMMessage] = []
        for item in messages:
            if isinstance(item, LLMMessage):
                msg = item
            elif isinstance(item, dict):
                try:
                    msg = LLMMessage(**item)
                except Exception as exc:
                    raise ValidationError(
                        f"Invalid message item: {exc}", provider="llm"
                    ) from exc
            else:
                raise ValidationError("Each message must be LLMMessage or dict", provider="llm")
            if not msg.content.strip():
                raise ValidationError("Message content must not be blank", provider="llm")
            normalized.append(msg)
        return normalized

    def _call_provider(
        self,
        provider: str,
        messages: list[LLMMessage],
        *,
        model: str | None,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        fallback_used: bool,
    ) -> LLMResponse:
        if provider == "groq":
            return self._call_groq(
                messages,
                model=model or self.config.groq_default_model,
                temperature=temperature,
                max_tokens=max_tokens,
                json_mode=json_mode,
                fallback_used=fallback_used,
            )
        return self._call_gemini(
            messages,
            model=model or self.config.gemini_default_model,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=json_mode,
            fallback_used=fallback_used,
        )

    def _call_groq(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        fallback_used: bool,
    ) -> LLMResponse:
        if not self.config.groq_api_key:
            raise ConfigurationError("GROQ_API_KEY is not configured", provider="groq")

        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        data = self._groq_http.request_json(
            "POST",
            f"{self.config.groq_base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.config.groq_api_key}",
                "Content-Type": "application/json",
            },
            json_body=body,
        )
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise UpstreamAPIError(
                "groq response missing 'choices'", provider="groq", retryable=False
            )
        first = choices[0] if isinstance(choices[0], dict) else {}
        message_obj = first.get("message") if isinstance(first.get("message"), dict) else {}
        content = message_obj.get("content")
        if not isinstance(content, str) or not content.strip():
            raise UpstreamAPIError(
                "groq response missing assistant message content",
                provider="groq",
                retryable=False,
            )

        raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage = {
            k: int(v)
            for k, v in raw_usage.items()
            if isinstance(v, int)
        }
        return LLMResponse(
            provider="groq",
            model=str(data.get("model") or model),
            content=content,
            finish_reason=first.get("finish_reason"),
            usage=usage,
            fallback_used=fallback_used,
        )

    def _call_gemini(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        fallback_used: bool,
    ) -> LLMResponse:
        if not self.config.gemini_api_key:
            raise ConfigurationError("GEMINI_API_KEY is not configured", provider="gemini")

        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]
        if not contents:
            contents = [{"role": "user", "parts": [{"text": "\n".join(system_parts)}]}]
            system_parts = []

        generation_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            generation_config["responseMimeType"] = "application/json"

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            body["systemInstruction"] = {
                "parts": [{"text": "\n".join(system_parts)}]
            }

        data = self._gemini_http.request_json(
            "POST",
            f"{self.config.gemini_base_url}/models/{model}:generateContent",
            params={"key": self.config.gemini_api_key},
            headers={"Content-Type": "application/json"},
            json_body=body,
        )
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise UpstreamAPIError(
                "gemini response missing 'candidates'", provider="gemini", retryable=False
            )
        first = candidates[0] if isinstance(candidates[0], dict) else {}
        content_obj = first.get("content") if isinstance(first.get("content"), dict) else {}
        parts = content_obj.get("parts") if isinstance(content_obj.get("parts"), list) else []
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)]
        combined = "".join(texts).strip()
        if not combined:
            raise UpstreamAPIError(
                "gemini response missing text parts", provider="gemini", retryable=False
            )

        usage_meta = (
            data.get("usageMetadata")
            if isinstance(data.get("usageMetadata"), dict)
            else {}
        )
        usage: dict[str, int] = {}
        if isinstance(usage_meta.get("promptTokenCount"), int):
            usage["prompt_tokens"] = usage_meta["promptTokenCount"]
        if isinstance(usage_meta.get("candidatesTokenCount"), int):
            usage["completion_tokens"] = usage_meta["candidatesTokenCount"]
        if isinstance(usage_meta.get("totalTokenCount"), int):
            usage["total_tokens"] = usage_meta["totalTokenCount"]

        return LLMResponse(
            provider="gemini",
            model=model,
            content=combined,
            finish_reason=first.get("finishReason"),
            usage=usage,
            fallback_used=fallback_used,
        )

    @staticmethod
    def _mock_response(messages: list[LLMMessage], *, json_mode: bool) -> LLMResponse:
        last_user = next(
            (m.content for m in reversed(messages) if m.role == "user"),
            messages[-1].content,
        )
        if json_mode:
            content = json.dumps(
                {
                    "summary": "Mock recovery recommendation",
                    "action": "reassign_gate",
                    "prompt_preview": last_user[:80],
                }
            )
        else:
            content = f"[MOCK LLM] Recovery analysis for: {last_user[:120]}"
        return LLMResponse(
            provider="mock",
            model="mock-llm",
            content=content,
            finish_reason="stop",
            usage={"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
            fallback_used=False,
        )
