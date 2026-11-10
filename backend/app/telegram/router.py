"""Telegram endpoints: /api/v1/telegram"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, get_org_context, OrgContext
from app.core.audit import record_audit
from app.core.config import settings
from app.core.db import get_db
from app.telegram import service as tg_service
from app.telegram.models import TelegramBinding
from app.users.models import User

router = APIRouter(prefix="/telegram", tags=["telegram"])
webhook_router = APIRouter(prefix="/integrations/webhooks", tags=["telegram"])


@router.post("/link-code")
async def create_link_code(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Authenticated one-time code for linking a Telegram chat."""
    if not (settings.TELEGRAM_BOT_TOKEN or settings.TELEGRAM_WEBHOOK_SECRET):
        raise HTTPException(status_code=503, detail="Telegram bot is not configured in this deployment")
    return await tg_service.create_link_code(db, user_id=user.id)


@router.get("/bindings")
async def list_bindings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        (
            await db.execute(
                select(TelegramBinding).where(
                    TelegramBinding.user_id == user.id, TelegramBinding.revoked_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(b.id),
                "organization_id": str(b.organization_id),
                "telegram_chat_id": b.telegram_chat_id,
                "telegram_username": b.telegram_username,
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ]
    }


@router.delete("/bindings/{binding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_binding(
    binding_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    binding = await db.get(TelegramBinding, binding_id)
    if binding is None or binding.user_id != user.id:
        raise HTTPException(status_code=404, detail="Binding not found")
    from datetime import UTC, datetime

    binding.revoked_at = datetime.now(UTC)
    await db.flush()
    await record_audit(
        db, "telegram.binding_revoked", "telegram_binding",
        actor_user_id=user.id, organization_id=binding.organization_id, resource_id=str(binding.id),
    )


@webhook_router.post("/telegram")
async def telegram_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    """Bot webhook: validates the secret header before processing anything."""
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not settings.TELEGRAM_WEBHOOK_SECRET or not secret or secret != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    update = await request.json()
    from app.worker import celery_app

    if settings.TELEGRAM_BOT_TOKEN:
        reply, binding = await tg_service.handle_update(db, update)
        if reply and binding is not None:
            chat_id = str((update.get("message") or {}).get("chat", {}).get("id", ""))
            try:
                await tg_service.TelegramAPIClient().send(chat_id, reply)
            except tg_service.TelegramError as exc:
                log_msg = f"telegram reply failed: {exc}"
                import logging

                logging.getLogger("socialpilot.telegram").warning(log_msg)
        return {"ok": True}
    # No bot token: acknowledge without replying (so webhooks don't churn)
    return {"ok": True, "warn": "bot token not configured"}
