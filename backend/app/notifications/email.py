"""Email delivery.

console backend: messages logged (dev). smtp backend: real SMTP.
Transactional templates for verification, invites and password reset.
"""

import asyncio
import smtplib
from email.message import EmailMessage

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)


def _render(subject: str, body: str) -> str:
    header = f"{settings.APP_NAME}\n{'-' * 40}\n\n"
    return body


async def send_email(to: str, subject: str, text_body: str) -> bool:
    """Send an email. Never raises beyond failure logging; returns success."""
    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(_render(subject, text_body))

    if settings.EMAIL_BACKEND != "smtp":
        # console backend: safe for dev; full body only, never partial secrets
        log.info(
            "email(console) to=%s subject=%s body=%s", to, subject, text_body
        )
        return True

    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _send_smtp, msg)
        log.info("email(smtp) sent to=%s subject=%s", to, subject)
        return True
    except Exception as exc:
        log.error("email send failed to=%s: %s", to, exc)
        return False


def _send_smtp(msg: EmailMessage) -> None:
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=30) as server:
        if settings.SMTP_USE_TLS:
            server.starttls()
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(msg)


def verification_email(verify_url: str) -> tuple[str, str]:
    return (
        "Verify your SocialPilot AI account",
        f"Welcome to {settings.APP_NAME}!\n\n"
        f"Verify your email address by opening this link (valid for 24 hours):\n{verify_url}\n",
    )


def invitation_email(org_name: str, invite_url: str, role: str) -> tuple[str, str]:
    return (
        f"You've been invited to {org_name} on {settings.APP_NAME}",
        f"You've been invited to join '{org_name}' as {role}.\n\n"
        f"Accept this invitation by opening (valid for 7 days):\n{invite_url}\n",
    )


def password_reset_email(reset_url: str) -> tuple[str, str]:
    return (
        f"Reset your {settings.APP_NAME} password",
        f"Reset your password by opening this link (valid for 2 hours):\n{reset_url}\n\n"
        "If you didn't request this, ignore this email - your password is unchanged.\n",
    )
