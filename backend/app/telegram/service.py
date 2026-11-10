"""Telegram bot service: message processing + Telegram API client.

Authentication model: actions resolve through TelegramBinding +
the user's own active memberships only. The bot token is used for
transport to api.telegram.org; a user id allowlist
(TELEGRAM_ALLOWED_USER_IDS) further restricts linking.
"""

import secrets
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.models import ContentStatus, GeneratedContent
from app.core.config import settings
from app.core.logging import get_logger
from app.organizations.models import Membership, Organization
from app.social_accounts.models import SocialPage
import app.workflows.models as wf
from app.telegram.models import TelegramBinding, TelegramLinkCode

log = get_logger(__name__)

LINK_CODE_TTL_MINUTES = 15

HELP_TEXT = (
    "Commands: /status (workspace state), /help. "
    "All actions run under your linked account only."
)


class TelegramError(Exception):
    pass


async def create_link_code(db: AsyncSession, *, user_id) -> dict:
    """One-time short code for chat linking (expired codes cleaned up)."""
    await db.execute(delete(TelegramLinkCode).where(TelegramLinkCode.expires_at < datetime.now(UTC)))
    code = secrets.token_hex(4).upper()
    expires = datetime.now(UTC) + timedelta(minutes=LINK_CODE_TTL_MINUTES)
    db.add(TelegramLinkCode(user_id=user_id, code=code, expires_at=expires))
    await db.flush()
    return {"code": code, "expires_in_minutes": LINK_CODE_TTL_MINUTES}


async def resolve_binding(db: AsyncSession, chat_id: str) -> TelegramBinding | None:
    res = await db.execute(
        select(TelegramBinding).where(
            TelegramBinding.telegram_chat_id == chat_id,
            TelegramBinding.revoked_at.is_(None),
        )
    )
    return res.scalar_one_or_none()


def _allowed_telegram_user(from_user_id: int) -> bool:
    """Allowlist gate from settings.TELEGRAM_ALLOWED_USER_IDS (CSV; empty = allow)."""
    allowed = settings.TELEGRAM_ALLOWED_USER_IDS
    ids = [s.strip() for s in (allowed or "").split(",") if s.strip()]
    if not ids:
        return True
    return str(from_user_id) in ids


async def handle_update(db: AsyncSession, update: dict) -> tuple[str, TelegramBinding | None]:
    """Process a Telegram update; returns (reply_text, binding)."""
    message = update.get("message") or update.get("edited_message")
    if not message:
        return "", None
    chat_id = str((message.get("chat") or {}).get("id") or "")
    from_user = message.get("from") or {}
    text = (message.get("text") or "").strip()
    if not chat_id:
        return "", None

    binding = await resolve_binding(db, chat_id)

    if text.startswith("/start"):
        parts = text.split()
        if binding is not None:
            return ("This chat is already linked.", binding)
        if len(parts) < 2:
            return (
                "Welcome! To link your SocialPilot workspace, request a code from the web app "
                "(Profile > Telegram > get code), then send: /start <CODE>",
                binding,
            )
        if not _allowed_telegram_user(int(from_user.get("id", 0) or 0)):
            return ("This Telegram account is not on the allowlist for linking.", binding)
        code = parts[1].upper().strip()
        link = (
            await db.execute(
                select(TelegramLinkCode).where(
                    TelegramLinkCode.code == code,
                    TelegramLinkCode.used_at.is_(None),
                    TelegramLinkCode.expires_at > datetime.now(UTC),
                )
            )
        ).scalar_one_or_none()
        if link is None:
            return ("Invalid or expired code. Request a fresh one from the web app.", binding)
        membership = (
            await db.execute(
                select(Membership)
                .where(Membership.user_id == link.user_id, Membership.is_active.is_(True))
                .order_by(Membership.created_at.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if membership is None:
            return ("Your account has no organization yet; create one in the web app first.", binding)
        org = await db.get(Organization, membership.organization_id)
        existing = (
            await db.execute(
                select(TelegramBinding).where(
                    TelegramBinding.telegram_chat_id == chat_id,
                    TelegramBinding.organization_id == membership.organization_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            existing.revoked_at = None
            existing.user_id = link.user_id
            binding = existing
        else:
            binding = TelegramBinding(
                user_id=link.user_id,
                organization_id=membership.organization_id,
                telegram_chat_id=chat_id,
                telegram_username=from_user.get("username"),
            )
            db.add(binding)
        link.used_at = datetime.now(UTC)
        await db.flush()
        org_name = org.name if org else "your org"
        return (f"Linked. Your commands now operate on the '{org_name}' workspace.", binding)

    if binding is None:
        return ("This chat is not linked yet. Use /start <code> with a code from the web app profile.", None)

    if text.startswith("/status"):
        org = await db.get(Organization, binding.organization_id)
        pending = await db.scalar(
            select(func.count(GeneratedContent.id)).where(
                GeneratedContent.organization_id == binding.organization_id,
                GeneratedContent.status == ContentStatus.PENDING_APPROVAL,
                GeneratedContent.deleted_at.is_(None),
            )
        )
        scheduled = await db.scalar(
            select(func.count(wf.ScheduleSlot.id)).where(
                wf.ScheduleSlot.organization_id == binding.organization_id,
                wf.ScheduleSlot.status == wf.ScheduleStatus.SCHEDULED,
            )
        )
        selected_pages = await db.scalar(
            select(func.count(SocialPage.id)).where(
                SocialPage.organization_id == binding.organization_id,
                SocialPage.is_selected.is_(True),
            )
        )
        org_name = org.name if org else "your org"
        return (
            f"Workspace '{org_name}': {int(pending or 0)} content pending approval, "
            f"{int(scheduled or 0)} scheduled posts across {int(selected_pages or 0)} selected pages. "
            "Open the web app for detail.",
            binding,
        )

    if text.startswith("/help") or not text:
        return (HELP_TEXT, binding)

    return ("Use /status or /help. Publishing only happens via the approved scheduling process.", binding)


class TelegramAPIClient:
    """Outgoing transport. Base URL overridable (tests + self-hosted gateways)."""

    def __init__(self, token: str | None = None, base_url: str | None = None):
        self.token = token if token is not None else settings.TELEGRAM_BOT_TOKEN
        self.base = (base_url or settings.TELEGRAM_API_BASE or "https://api.telegram.org").rstrip("/")

    async def send(self, chat_id: str, text: str) -> dict:
        if not self.token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not configured")
        async with httpx.AsyncClient(timeout=15) as client:
            res = await client.post(
                f"{self.base}/bot{self.token}/sendMessage",
                json={"chat_id": chat_id, "text": text[:4000]},
            )
        if res.status_code >= 400:
            log.info("telegram send failed: %s %s", res.status_code, res.text[:200])
            raise TelegramError(f"telegram API error {res.status_code}")
        return res.json()
