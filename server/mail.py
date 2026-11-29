"""Outbound mail. Tests use MemoryMailer. Production uses Resend."""

from __future__ import annotations

import html
import logging
from dataclasses import dataclass, field

import httpx

logger = logging.getLogger("flightpricer.mail")

BRAND = "#14352c"
CREAM = "#f4f1e8"
INK = "#1b1b1b"
MUTED = "#5c625e"


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str
    reply_to: str = ""


class Mailer:
    def send(self, message: EmailMessage) -> None:
        raise NotImplementedError


@dataclass
class MemoryMailer(Mailer):
    outbox: list[dict] = field(default_factory=list)

    def send(self, message: EmailMessage) -> None:
        self.outbox.append(
            {
                "to": message.to,
                "subject": message.subject,
                "text": message.text,
                "html": message.html,
                "reply_to": message.reply_to,
            }
        )


class ConsoleMailer(Mailer):
    def send(self, message: EmailMessage) -> None:
        print(
            f"\n----- email to {message.to} -----\nSubject: {message.subject}\n\n{message.text}\n----- end email -----\n",
            flush=True,
        )


class ResendMailer(Mailer):
    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    def send(self, message: EmailMessage) -> None:
        payload: dict = {
            "from": self.sender,
            "to": [message.to],
            "subject": message.subject,
            "text": message.text,
            "html": message.html,
        }
        if message.reply_to:
            payload["reply_to"] = message.reply_to
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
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


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def branded_email(
    *,
    preview: str,
    heading: str,
    body: str,
    button_label: str | None = None,
    button_url: str | None = None,
    footer: str,
) -> tuple[str, str]:
    """Return plain-text and HTML parts. The button URL is shown as the same visible link."""
    text_parts = [heading, "", body]
    if button_label and button_url:
        text_parts.extend(["", f"{button_label}:", button_url])
    text_parts.extend(["", footer])
    text = "\n".join(text_parts) + "\n"

    button_html = ""
    if button_label and button_url:
        href = _esc(button_url)
        label = _esc(button_label)
        button_html = f"""
      <p style="margin:28px 0 8px;">
        <a href="{href}" style="display:inline-block;background:{BRAND};color:{CREAM};text-decoration:none;font-family:Arial,Helvetica,sans-serif;font-size:16px;font-weight:bold;padding:12px 20px;border-radius:6px;">{label}</a>
      </p>
      <p style="margin:0 0 24px;font-family:Arial,Helvetica,sans-serif;font-size:13px;line-height:1.5;color:{MUTED};">Or paste this link into your browser:<br><a href="{href}" style="color:{BRAND};text-decoration:underline;word-break:break-all;">{href}</a></p>
"""
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(heading)}</title>
</head>
<body style="margin:0;padding:0;background:#e8e4d8;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{_esc(preview)}</div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#e8e4d8;padding:24px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:{CREAM};border-radius:10px;overflow:hidden;">
          <tr>
            <td style="background:{BRAND};color:{CREAM};padding:20px 28px;font-family:Georgia,Times,serif;font-size:22px;font-weight:bold;">FareWatch</td>
          </tr>
          <tr>
            <td style="padding:28px;">
              <h1 style="margin:0 0 16px;font-family:Georgia,Times,serif;font-size:24px;line-height:1.3;color:{INK};">{_esc(heading)}</h1>
              <p style="margin:0;font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.6;color:{INK};">{_esc(body).replace(chr(10), "<br>")}</p>
              {button_html}
              <p style="margin:24px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.5;color:{MUTED};">{_esc(footer)}</p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
    return text, html_doc
