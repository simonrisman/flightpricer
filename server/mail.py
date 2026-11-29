"""Outbound mail. Tests use MemoryMailer. Production uses Resend."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

logger = logging.getLogger("flightpricer.mail")


class Mailer:
    def send(self, to: str, subject: str, text: str) -> None:
        raise NotImplementedError


@dataclass
class MemoryMailer(Mailer):
    outbox: list[dict] = field(default_factory=list)

    def send(self, to: str, subject: str, text: str) -> None:
        self.outbox.append({"to": to, "subject": subject, "text": text})


class ConsoleMailer(Mailer):
    def send(self, to: str, subject: str, text: str) -> None:
        print(f"\n----- email to {to} -----\nSubject: {subject}\n\n{text}\n----- end email -----\n", flush=True)


class ResendMailer(Mailer):
    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    def send(self, to: str, subject: str, text: str) -> None:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"from": self.sender, "to": [to], "subject": subject, "text": text},
            timeout=20,
        )
        if response.status_code >= 400:
            logger.error("resend failed status=%s", response.status_code)
            raise RuntimeError(f"email provider returned {response.status_code}")


def build_mailer(backend: str, api_key: str, sender: str) -> Mailer:
    if backend == "memory":
        return MemoryMailer()
    if backend == "console":
        return ConsoleMailer()
    if backend == "resend":
        if not api_key or not sender:
            raise RuntimeError("RESEND_API_KEY and EMAIL_FROM are required to send mail.")
        return ResendMailer(api_key, sender)
    raise RuntimeError(f"Unknown EMAIL_BACKEND {backend!r}. Use resend or console.")
