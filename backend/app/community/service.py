"""Community inbox service: webhook materialization, classification, replies."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.interfaces import AIProviderUnavailable
from app.ai.registry import get_registry
from app.community.models import (
    ConversationStatus,
    InboxConversation,
    InboxMessage,
    InboxFAQBinding,
    MessageDirection,
    MessageOrigin,
    MessageVisibility,
)
from app.content.models import AIUsage
from app.core.audit import record_audit
from app.core.logging import get_logger
from app.social_accounts.models import SocialPage

log = get_logger(__name__)


async def materialize_webhook_change(
    db: AsyncSession,
    *,
    organization_id: uuid.UUID,
    page_id: uuid.UUID,
    field: str,
    value: dict,
) -> dict:
    """Convert one webhook change (feed/comment/message) into conversation+message."""

    item = value.get("item", "")
    verb = value.get("verb", "")
    if item not in ("comment", "post", "message"):
        return {"materialized": False}
    external_id = str(value.get("comment_id") or value.get("post_id") or value.get("mid") or "")
    if not external_id:
        return {"materialized": False}
    text = value.get("message") or ""
    conversation = await db.execute(
        select(InboxConversation).where(
            InboxConversation.organization_id == organization_id,
            InboxConversation.external_thread_id == external_id,
        )
    )
    conv = conversation.scalar_one_or_none()
    if conv is None:
        conv = InboxConversation(
            organization_id=organization_id,
            page_id=page_id,
            external_thread_id=external_id,
            external_customer_id=value.get("from"),
            first_message_at=datetime.now(UTC),
        )
        conv.last_message_at = conv.first_message_at
        db.add(conv)
        await db.flush()
    else:
        conv.last_message_at = datetime.now(UTC)

    dupe = await db.execute(
        select(InboxMessage.id).where(
            InboxMessage.conversation_id == conv.id,
            InboxMessage.external_event_id == external_id,
        )
    )
    if dupe.scalar_one_or_none() is not None:
        return {"materialized": False, "duplicate": True}

    direction = MessageDirection.OUTGOING if verb == "self" or item == "post" else MessageDirection.INCOMING
    if (value.get("from") and value.get("from") == str(external_id)) is False:
        direction = MessageDirection.INCOMING
    needs_attention = bool(direction == MessageDirection.INCOMING and text)
    msg = InboxMessage(
        conversation_id=conv.id,
        external_event_id=external_id,
        direction=direction,
        origin=MessageOrigin.COMMENT if item == "comment" else MessageOrigin.REPLY,
        message_text=(text or None)[:4000],
        external_author_id=value.get("from"),
        created_at=datetime.now(UTC),
        needs_attention=needs_attention,
        parent_external_id=value.get("parent_id"),
    )
    db.add(msg)
    await db.flush()
    if needs_attention:
        await _classify_message(db, conv, msg, str(page_id))
    return {"materialized": True, "conversation_id": str(conv.id), "message_id": str(msg.id)}


async def _classify_message(
    db: AsyncSession, conv: InboxConversation, msg: InboxMessage, page_id: str
) -> None:
    """AI classification (general_question vs product_enquiry etc.)."""
    page = await db.get(SocialPage, uuid.UUID(page_id))
    brand = (page.brand_profile or {}) if page else {}
    try:
        registry = get_registry()
        classification = await registry.classifier.classify(msg.message_text or "", context="")
        msg.classification = {
            "category": classification.category,
            "confidence": classification.confidence,
            "reasoning": classification.reasoning,
        }
        db.add(
            AIUsage(
                organization_id=conv.organization_id,
                usage_kind="classification",
                provider=getattr(registry.classifier, "provider_name", "unknown"),
            )
        )
    except AIProviderUnavailable as exc:
        msg.classification = {"category": "other", "confidence": 0.0, "reasoning": str(exc)}

