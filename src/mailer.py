from __future__ import annotations

import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import httpx

logger = logging.getLogger(__name__)


def _parse_recipients(raw_to: str) -> list[str]:
    recipients = [addr.strip() for addr in (raw_to or "").split(",") if addr.strip()]
    if not recipients:
        raise ValueError("缺少 MAIL_TO 收件人配置。")
    return recipients


def send_via_resend(
    subject: str,
    html_body: str,
    plain_body: str,
    mail_from: str,
    recipients: list[str],
) -> None:
    """通过 Resend REST API 发送邮件（零额外 SDK 依赖）。"""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("MAIL_PROVIDER=resend 时必须设置 RESEND_API_KEY。")

    response = httpx.post(
        "https://api.resend.com/emails",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "from": mail_from,
            "to": recipients,
            "subject": subject,
            "html": html_body,
            "text": plain_body,
        },
        timeout=20.0,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Resend API 发送失败 (HTTP {response.status_code}): {response.text}"
        )
    logger.info("Resend 邮件发送成功: %s", response.json().get("id", "ok"))


def send_via_smtp(
    subject: str,
    html_body: str,
    plain_body: str,
    mail_from: str,
    recipients: list[str],
) -> None:
    """通过通用 SMTP（SSL 465 或 STARTTLS 587）发送邮件。"""
    host = os.getenv("SMTP_HOST", "").strip()
    port = int(os.getenv("SMTP_PORT", "465").strip() or "465")
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASS", "").strip()

    if not host or not user or not password:
        raise RuntimeError("MAIL_PROVIDER=smtp 时必须设置 SMTP_HOST、SMTP_USER、SMTP_PASS。")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = mail_from
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(user, password)
            server.sendmail(user, recipients, msg.as_string())
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            server.sendmail(user, recipients, msg.as_string())

    logger.info("SMTP 邮件发送成功 -> %s", ", ".join(recipients))


def send_email(subject: str, html_body: str, plain_body: str) -> None:
    """按环境变量 MAIL_PROVIDER 分发邮件。"""
    provider = (os.getenv("MAIL_PROVIDER") or "resend").strip().lower()
    mail_from = (os.getenv("MAIL_FROM") or "Morning Chale <onboarding@resend.dev>").strip()
    recipients = _parse_recipients(os.getenv("MAIL_TO") or "")

    if provider == "resend":
        send_via_resend(subject, html_body, plain_body, mail_from, recipients)
    elif provider == "smtp":
        send_via_smtp(subject, html_body, plain_body, mail_from, recipients)
    else:
        raise ValueError(f"不支持的 MAIL_PROVIDER={provider!r}，请使用 'resend' 或 'smtp'。")
