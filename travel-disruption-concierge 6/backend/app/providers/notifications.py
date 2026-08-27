"""Notification transports.

The mock captures messages in memory (and the DB) so the demo can show exactly
what the traveller received. SMTP and Twilio adapters implement the same
interface for production use.
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import settings
from app.providers.base import NotificationResult, ProviderError, TransientProviderError

_OUTBOX: list[dict] = []
_SENT_KEYS: dict[str, NotificationResult] = {}


def outbox() -> list[dict]:
    return list(_OUTBOX)


def reset_outbox() -> None:
    _OUTBOX.clear()
    _SENT_KEYS.clear()


class MockNotificationProvider:
    name = "mock-notify"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str,
        body: str,
        idempotency_key: str,
    ) -> NotificationResult:
        if idempotency_key in _SENT_KEYS:
            previous = _SENT_KEYS[idempotency_key]
            return NotificationResult(
                channel=previous.channel,
                status=previous.status,
                recipient=previous.recipient,
                provider_ref=previous.provider_ref,
                meta={**previous.meta, "idempotent_replay": True},
            )
        if self.fail:
            return NotificationResult(
                channel=channel,
                status="FAILED",
                recipient=recipient,
                error="Notification gateway rejected the message.",
            )
        _OUTBOX.append(
            {"channel": channel, "recipient": recipient, "subject": subject, "body": body}
        )
        result = NotificationResult(
            channel=channel,
            status="SENT",
            recipient=recipient,
            provider_ref=f"MOCKMSG-{len(_OUTBOX):04d}",
        )
        _SENT_KEYS[idempotency_key] = result
        return result


class SmtpNotificationProvider:
    name = "smtp"

    def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str,
        body: str,
        idempotency_key: str,
    ) -> NotificationResult:
        if channel != "email":
            raise ProviderError(f"SMTP provider cannot send on channel {channel}", code="UNSUPPORTED_CHANNEL")
        if not settings.smtp_host:
            raise ProviderError("SMTP_HOST is not configured.", code="MISSING_CONFIG")
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.smtp_from
        message["To"] = recipient
        message["X-Idempotency-Key"] = idempotency_key
        message.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                server.starttls()
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(message)
        except smtplib.SMTPServerDisconnected as exc:
            raise TransientProviderError(f"SMTP disconnected: {exc}") from exc
        except smtplib.SMTPException as exc:
            raise ProviderError(f"SMTP send failed: {exc}", code="SMTP_ERROR") from exc
        return NotificationResult(channel="email", status="SENT", recipient=recipient)


class TwilioNotificationProvider:
    name = "twilio"

    def send(
        self,
        *,
        channel: str,
        recipient: str,
        subject: str,
        body: str,
        idempotency_key: str,
    ) -> NotificationResult:
        if not settings.twilio_account_sid or not settings.twilio_auth_token:
            raise ProviderError("Twilio credentials are not configured.", code="MISSING_CONFIG")
        import httpx

        url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_account_sid}/Messages.json"
        text = f"{subject}\n\n{body}" if subject else body
        response = httpx.post(
            url,
            data={"From": settings.twilio_from_number, "To": recipient, "Body": text[:1500]},
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            timeout=20.0,
        )
        if response.status_code >= 500:
            raise TransientProviderError(f"Twilio unavailable ({response.status_code}).")
        if response.status_code >= 400:
            raise ProviderError(f"Twilio rejected the message: {response.text}", code="TWILIO_ERROR")
        return NotificationResult(
            channel=channel,
            status="SENT",
            recipient=recipient,
            provider_ref=response.json().get("sid", ""),
        )
