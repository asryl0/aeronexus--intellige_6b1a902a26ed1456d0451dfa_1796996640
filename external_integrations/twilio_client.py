"""Twilio REST API client for AeroNexus passenger notifications."""

from __future__ import annotations

import re
import uuid

import httpx

from .config import IntegrationConfig
from .exceptions import ConfigurationError, UpstreamAPIError, ValidationError
from .http import BaseHTTPClient
from .models import SMSNotificationResult

E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")


def mask_phone_number(number: str) -> str:
    """Mask all but the last 4 digits of a phone number for safe logging."""
    cleaned = number.removeprefix("whatsapp:")
    if len(cleaned) <= 4:
        return "****"
    return f"{'*' * (len(cleaned) - 4)}{cleaned[-4:]}"


class TwilioClient:
    """Client for sending SMS or WhatsApp messages via Twilio Messages API."""

    def __init__(
        self,
        config: IntegrationConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or IntegrationConfig.from_env()
        self._http = BaseHTTPClient(
            provider="twilio",
            timeout_seconds=self.config.http_timeout_seconds,
            max_retries=self.config.http_max_retries,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def send_sms(
        self,
        *,
        to_number: str,
        body: str,
        from_number: str | None = None,
        channel: str = "sms",
    ) -> SMSNotificationResult:
        """Send an SMS or WhatsApp passenger notification.

        Args:
            to_number: Recipient phone number in E.164 format (e.g., ``+14155552671``).
            body: Message text (1..1600 characters).
            from_number: Optional override for ``TWILIO_FROM_NUMBER``.
            channel: ``"sms"`` or ``"whatsapp"``.
        """
        if channel not in {"sms", "whatsapp"}:
            raise ValidationError(
                "channel must be 'sms' or 'whatsapp'", provider="twilio"
            )

        to_clean = to_number.strip()
        if not E164_RE.match(to_clean):
            raise ValidationError(
                "to_number must be in E.164 format (e.g. +14155552671)",
                provider="twilio",
            )

        msg_body = body.strip()
        if not msg_body:
            raise ValidationError("Message body must not be empty", provider="twilio")
        if len(msg_body) > 1600:
            raise ValidationError(
                "Message body exceeds 1600 character limit", provider="twilio"
            )

        sender = (from_number or self.config.twilio_from_number or "").strip()
        if self.config.mock_mode:
            return SMSNotificationResult(
                message_sid=f"SM_MOCK_{uuid.uuid4().hex[:16]}",
                status="queued",
                to_masked=mask_phone_number(to_clean),
                from_number=sender or "+15005550006",
                provider="mock",
                metadata={"channel": channel},
            )

        if not self.config.twilio_account_sid or not self.config.twilio_auth_token:
            raise ConfigurationError(
                "TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN must be configured",
                provider="twilio",
            )
        if not sender or not E164_RE.match(sender):
            raise ConfigurationError(
                "TWILIO_FROM_NUMBER must be configured in E.164 format",
                provider="twilio",
            )

        formatted_to = f"whatsapp:{to_clean}" if channel == "whatsapp" else to_clean
        formatted_from = f"whatsapp:{sender}" if channel == "whatsapp" else sender

        url = (
            f"{self.config.twilio_base_url}/Accounts/"
            f"{self.config.twilio_account_sid}/Messages.json"
        )
        data = self._http.request_json(
            "POST",
            url,
            form_data={
                "To": formatted_to,
                "From": formatted_from,
                "Body": msg_body,
            },
            auth=(self.config.twilio_account_sid, self.config.twilio_auth_token),
        )
        sid = data.get("sid")
        if not isinstance(sid, str) or not sid.strip():
            raise UpstreamAPIError(
                "twilio response missing 'sid'", provider="twilio", retryable=False
            )

        return SMSNotificationResult(
            message_sid=sid,
            status=str(data.get("status") or "queued"),
            to_masked=mask_phone_number(to_clean),
            from_number=sender,
            provider="twilio",
            raw_error_code=(
                int(data["error_code"])
                if isinstance(data.get("error_code"), int)
                else None
            ),
            metadata={"channel": channel},
        )
