# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage as StdEmailMessage

import httpx
from pydantic import BaseModel, ConfigDict, Field

from loamgrid_core.config import Settings


class EmailMessage(BaseModel):
    """Transactional or operational digest email payload."""

    model_config = ConfigDict(extra="forbid")

    to: str
    subject: str
    text_body: str
    html_body: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)


class EmailAdapter(ABC):
    """Swappable email delivery interface (Mailpit SMTP locally, Resend API in cloud)."""

    @abstractmethod
    def send(self, message: EmailMessage) -> str: ...


class SMTPEmailAdapter(EmailAdapter):
    """SMTP delivery adapter supporting Mailpit locally and authenticated TLS relays."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        email_from: str,
        username: str | None = None,
        password: str | None = None,
        use_tls: bool = False,
        timeout_s: float = 10.0,
    ) -> None:
        self.host = host
        self.port = port
        self.email_from = email_from
        self.username = username
        self.password = password
        self.use_tls = use_tls
        self.timeout_s = timeout_s

    def send(self, message: EmailMessage) -> str:
        mime_msg = StdEmailMessage()
        mime_msg["From"] = self.email_from
        mime_msg["To"] = message.to
        mime_msg["Subject"] = message.subject
        for header_name, header_val in message.headers.items():
            mime_msg[header_name] = header_val

        mime_msg.set_content(message.text_body)
        if message.html_body:
            mime_msg.add_alternative(message.html_body, subtype="html")

        with smtplib.SMTP(self.host, self.port, timeout=self.timeout_s) as smtp:
            if self.use_tls:
                smtp.starttls()
            if self.username and self.password:
                smtp.login(self.username, self.password)
            smtp.send_message(mime_msg)

        return mime_msg.get("Message-ID", "smtp-sent")


class ResendEmailAdapter(EmailAdapter):
    """Resend HTTPS API email adapter for zero-cost cloud deployments."""

    def __init__(
        self,
        *,
        api_key: str,
        email_from: str,
        api_url: str = "https://api.resend.com/emails",
        timeout_s: float = 10.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.email_from = email_from
        self.api_url = api_url
        self.timeout_s = timeout_s
        self._http_client = http_client

    def send(self, message: EmailMessage) -> str:
        payload: dict[str, object] = {
            "from": self.email_from,
            "to": [message.to],
            "subject": message.subject,
            "text": message.text_body,
        }
        if message.html_body:
            payload["html"] = message.html_body
        if message.headers:
            payload["headers"] = message.headers

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        if self._http_client is not None:
            response = self._http_client.post(
                self.api_url,
                headers=headers,
                json=payload,
                timeout=self.timeout_s,
            )
        else:
            with httpx.Client(timeout=self.timeout_s) as client:
                response = client.post(self.api_url, headers=headers, json=payload)

        response.raise_for_status()
        data = response.json()
        return str(data.get("id", "resend-sent"))


def create_email_adapter(settings: Settings) -> EmailAdapter:
    """Construct the configured EmailAdapter from validated settings."""
    if settings.EMAIL_PROVIDER == "resend":
        if settings.RESEND_API_KEY is None:
            raise ValueError("RESEND_API_KEY is required when EMAIL_PROVIDER='resend'.")
        return ResendEmailAdapter(
            api_key=settings.RESEND_API_KEY.get_secret_value(),
            email_from=settings.EMAIL_FROM,
        )

    return SMTPEmailAdapter(
        host=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
        email_from=settings.EMAIL_FROM,
        username=settings.SMTP_USER,
        password=(
            settings.SMTP_PASSWORD.get_secret_value()
            if settings.SMTP_PASSWORD is not None
            else None
        ),
        use_tls=settings.SMTP_USE_TLS,
    )
