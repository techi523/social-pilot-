"""Community inbox endpoints: /api/v1/inbox"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.interfaces import AIProviderUnavailable
from app.ai.registry import get_registry
from app.auth.dependencies import OrgContext, get_org_context, require_permission
from app.community.models import (
    ConversationStatus,
    InboxConversation,
    InboxMessage,
    InboxFAQBinding,
    MessageDirection,
    MessageOrigin,
)
from app.content.models import AIUsage, ContentKind, ContentStatus, GeneratedContent
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.core.rate_limit import enforce_rate_limit
from app.integrations.meta.client import GraphClient
from app.social_accounts.models import SocialPage

router = APIRouter(prefix="/inbox", tags=["community"])


class AssignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None


class ReplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)


class FAQBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_category: str = Field(max_length=60)
    page_id: uuid.UUID | None = None
    mode: str = Field(default="human_approved")
    training_data: dict | None = None


def _conv_json(c: InboxConversation) -> dict:
    return {
        "id": str(c.id),
        "page_id": str(c.page_id),
        "status": c.status.value,
        "external_thread_id": c.external_thread_id,
        "subject_customer": c.subject_customer,
        "external_customer_id": c.external_customer_id,
        "first_message_at": c.first_message_at.isoformat() if c.first_message_at else None,
        "last_message_at": c.last_message_at.isoformat() if c.last_message_at else None,
        "assigned_admin_id": str(c.assigned_admin_id) if c.assigned_admin_id else None,
        "preferences": c.preferences,
    }


def _msg_json(m: InboxMessage) -> dict:
    return {
        "id": str(m.id),
        "direction": m.direction.value,
        "message_text": m.message_text,
        "needs_attention": m.needs_attention,
        "visibility": m.visibility.value,
        "classification": m.classification,
        "external_author_id": m.external_author_id,
        "external_author_name": m.external_author_name,
        "external_message_id": m.external_message_id,
        "created_at": m.created_at.isoformat(),
    }


async def _load_conversation(db, conv_id: uuid.UUID, org_id: uuid.UUID) -> InboxConversation:
    conv = await db.get(InboxConversation, conv_id)
    if conv is None or conv.organization_id != org_id or conv.status == ConversationStatus.DELETED:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.get("/conversations")
async def list_conversations(
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_VIEW)),
    db: AsyncSession = Depends(get_db),
    conversation_status: ConversationStatus | None = Query(default=None, alias="status"),
    page_id: uuid.UUID | None = Query(default=None),
    assigned: bool | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(InboxConversation).where(
        InboxConversation.organization_id == ctx.organization.id,
        InboxConversation.status != ConversationStatus.DELETED,
    )
    count_q = select(func.count(InboxConversation.id)).where(
        InboxConversation.organization_id == ctx.organization.id,
        InboxConversation.status != ConversationStatus.DELETED,
    )
    if conversation_status:
        q, count_q = (
            q.where(InboxConversation.status == conversation_status),
            count_q.where(InboxConversation.status == conversation_status),
        )
    if page_id:
        q, count_q = (
            q.where(InboxConversation.page_id == page_id),
            count_q.where(InboxConversation.page_id == page_id),
        )
    if assigned:
        q, count_q = (
            q.where(InboxConversation.assigned_admin_id.is_not(None)),
            count_q.where(InboxConversation.assigned_admin_id.is_not(None)),
        )
    total = await db.scalar(count_q)
    rows = (
        (
            await db.execute(
                q.order_by(InboxConversation.last_message_at.desc().nullslast(),
                           InboxConversation.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return {"total": int(total or 0), "limit": limit, "offset": offset, "items": [_conv_json(c) for c in rows]}


@router.get("/conversations/{conversation_id}")
async def conversation_detail(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conv = await _load_conversation(db, conversation_id, ctx.organization.id)
    rows = (
        (
            await db.execute(
                select(InboxMessage)
                .where(InboxMessage.conversation_id == conv.id)
                .order_by(InboxMessage.created_at.asc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    return {**_conv_json(conv), "messages": [_msg_json(m) for m in rows]}


@router.post("/conversations/{conversation_id}/assign")
async def assign_conversation(
    conversation_id: uuid.UUID,
    body: AssignBody,
    request: Request,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_REPLY)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="inbox-assign", limit=30, window_seconds=60)
    conv = await _load_conversation(db, conversation_id, ctx.organization.id)
    if body.user_id is not None:
        from app.organizations.models import Membership

        membership = (
            await db.execute(
                select(Membership).where(
                    Membership.user_id == body.user_id,
                    Membership.organization_id == ctx.organization.id,
                    Membership.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            raise HTTPException(status_code=404, detail="User is not a member of this organization")
    conv.assigned_admin_id = body.user_id
    await db.flush()
    await record_audit(
        db, "inbox.assigned", "inbox_conversation", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(conv.id),
        context={"assignee": str(body.user_id) if body.user_id else "unassigned"},
    )
    return _conv_json(conv)


@router.post("/conversations/{conversation_id}/hide")
async def hide_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_MODERATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="inbox-hide", limit=30, window_seconds=60)
    conv = await _load_conversation(db, conversation_id, ctx.organization.id)
    conv.status = ConversationStatus.HIDDEN
    await db.flush()
    await record_audit(
        db, "inbox.conversation_hidden", "inbox_conversation", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(conv.id),
    )
    return _conv_json(conv)


@router.post("/conversations/{conversation_id}/restore")
async def restore_conversation(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_MODERATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conv = await _load_conversation(db, conversation_id, ctx.organization.id)
    conv.status = ConversationStatus.OPEN
    await db.flush()
    return _conv_json(conv)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_MODERATE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    conv = await _load_conversation(db, conversation_id, ctx.organization.id)
    conv.status = ConversationStatus.DELETED
    await record_audit(
        db, "inbox.conversation_deleted", "inbox_conversation", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(conv.id),
    )


class ClassifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = True


@router.post("/messages/{message_id}/classify")
async def classify_message(
    message_id: uuid.UUID,
    request: Request,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="inbox-classify", limit=30, window_seconds=60)
    msg = await _load_message(db, message_id, ctx.organization.id)
    if not msg.message_text:
        raise HTTPException(status_code=409, detail="Message has no text to classify")
    try:
        classifier = get_registry().classifier
        result = await classifier.classify(msg.message_text)
        msg.classification = {
            "category": result.category,
            "confidence": result.confidence,
            "reasoning": result.reasoning,
        }
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return _msg_json(msg)


async def _load_message(db, message_id: uuid.UUID, org_id: uuid.UUID) -> InboxMessage:
    from app.community.models import InboxConversation

    res = await db.execute(
        select(InboxMessage)
        .join(InboxConversation, InboxMessage.conversation_id == InboxConversation.id)
        .where(
            InboxMessage.id == message_id,
            InboxConversation.organization_id == org_id,
            InboxConversation.status != ConversationStatus.DELETED,
        )
    )
    msg = res.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=404, detail="Message not found")
    return msg


class SuggestReplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tone: str | None = Field(default=None, max_length=120)
    extra_verified_facts: dict[str, str] | None = None


@router.post("/messages/{message_id}/suggest-reply", status_code=status.HTTP_202_ACCEPTED)
async def suggest_reply(
    message_id: uuid.UUID,
    body: SuggestReplyBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_REPLY)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Draft a reply suggestion — NEVER auto-sent; humans approve then send."""
    msg = await _load_message(db, message_id, ctx.organization.id)
    if msg.direction != MessageDirection.INCOMING:
        raise HTTPException(status_code=409, detail="Only incoming messages get replies")
    if not msg.message_text:
        raise HTTPException(status_code=409, detail="Message has no text to reply to")
    conv = await db.get(InboxConversation, msg.conversation_id)
    page = await db.get(SocialPage, conv.page_id)
    brand_profile = (page.brand_profile or {}) if page else {}
    facts = dict((page.content_strategy or {}).get("verified_facts") or {}) if page else {}
    if body:
        facts.update(body.extra_verified_facts or {})
    tone = (body.tone if body else None) or (brand_profile.get("tone") or "friendly, professional")
    try:
        reply = await get_registry().replies.generate_reply(
            comment_text=msg.message_text,
            context=f"Inbox conversation {conv.external_thread_id}",
            brand_profile=brand_profile,
            verified_facts=facts,
            tone=str(tone)[:120],
            conversation_history=[],
        )
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    content = GeneratedContent(
        organization_id=conv.organization_id,
        page_id=conv.page_id,
        kind=ContentKind.COMMENT_REPLY,
        status=ContentStatus.PENDING_APPROVAL,
        body=reply.reply_text,
        language=brand_profile.get("default_language", "en"),
        ai_provider=getattr(get_registry().replies, "provider_name", "unknown"),
        ai_model=getattr(get_registry().replies, "model_name", ""),
        generation_meta={
            "target_message_id": str(msg.id),
            "conversation_id": str(conv.id),
            "confidence": reply.confidence,
        },
        brief={"tone": tone, "verified_facts": facts},
    )
    db.add(content)
    await db.flush()
    ids = list(msg.generated_reply_ids or [])
    ids.append(str(content.id))
    msg.generated_reply_ids = ids
    db.add(
        AIUsage(
            organization_id=conv.organization_id,
            user_id=ctx.user.id,
            content_id=content.id,
            usage_kind="text",
            provider=content.ai_provider,
            model=content.ai_model,
        )
    )
    await db.flush()
    return {
        "reply_suggestion": {
            "content_id": str(content.id),
            "status": content.status.value,
            "text": reply.reply_text,
            "confidence": reply.confidence,
        }
    }


@router.post("/messages/{message_id}/reply", status_code=status.HTTP_202_ACCEPTED)
async def send_reply(
    message_id: uuid.UUID,
    body: ReplyBody,
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_REPLY)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Human-approved send: message text is posted as a comment reply on Facebook."""
    msg = await _load_message(db, message_id, ctx.organization.id)
    conv = await db.get(InboxConversation, msg.conversation_id)
    page = await db.get(SocialPage, conv.page_id)
    external_target = msg.external_message_id or msg.external_event_id
    if not external_target:
        raise HTTPException(status_code=409, detail="Message has no external reference to reply to")

    # resolve page token
    from app.social_accounts.models import OAuthToken, OAuthTokenPurpose
    from app.core.security import decrypt_secret

    token_row = (
        await db.execute(
            select(OAuthToken)
            .where(OAuthToken.social_page_id == page.id, OAuthToken.purpose == OAuthTokenPurpose.PAGE_TOKEN)
            .order_by(OAuthToken.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if token_row is None:
        token_row = (
            await db.execute(
                select(OAuthToken)
                .where(OAuthToken.social_account_id == page.account_id, OAuthToken.purpose == OAuthTokenPurpose.PAGE_TOKEN)
                .order_by(OAuthToken.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if token_row is None:
        raise HTTPException(status_code=409, detail="Page token unavailable; reconnect the page")
    token = decrypt_secret(token_row.encrypted_token)


    async with GraphClient(token) as client:
        result = await client.post(
            f"{external_target}/comments",
            data={"message": body.text[:2000]},
        )
    reply_id = str(result.get("id", "")) if isinstance(result, dict) else ""

    reply_msg = InboxMessage(
        conversation_id=conv.id,
        external_event_id=reply_id or f"outbox-{uuid.uuid4().hex[:16]}",
        direction=MessageDirection.OUTGOING,
        origin=MessageOrigin.REPLY,
        message_text=body.text,
        external_message_id=reply_id or None,
        created_at=datetime.now(UTC),
        external_author_id=str(page.external_page_id),
        needs_attention=False,
    )
    db.add(reply_msg)
    msg.needs_attention = False
    conv.last_message_at = datetime.now(UTC)
    await db.flush()
    await record_audit(
        db, "inbox.reply_sent", "inbox_message", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(reply_msg.id),
        context={"conversation_id": str(conv.id), "external_target": external_target},
    )
    return {"reply_id": str(reply_msg.id), "external_reply_id": reply_id or None}


# --- FAQ automation bindings -------------------------------------------


@router.get("/faq")
async def list_faq_bindings(
    ctx: OrgContext = Depends(require_permission(Permission.INBOX_REPLY)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        (
            await db.execute(
                select(InboxFAQBinding).where(InboxFAQBinding.organization_id == ctx.organization.id)
            )
        )
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(b.id),
                "conversation_category": b.conversation_category,
                "page_id": str(b.page_id) if b.page_id else None,
                "mode": b.mode,
                "training_data": b.training_data,
            }
            for b in rows
        ]
    }


@router.post("/faq", status_code=status.HTTP_201_CREATED)
async def upsert_faq_binding(
    body: FAQBody,
    ctx: OrgContext = Depends(require_permission(Permission.AUTOMATION_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if body.mode not in ("human_approved", "hidden"):
        raise HTTPException(status_code=422, detail="mode must be human_approved or hidden")
    existing = (
        await db.execute(
            select(InboxFAQBinding).where(
                InboxFAQBinding.organization_id == ctx.organization.id,
                InboxFAQBinding.conversation_category == body.conversation_category,
            )
        )
    ).scalar_one_or_none()
    binding = existing or InboxFAQBinding(
        organization_id=ctx.organization.id,
        conversation_category=body.conversation_category,
    )
    binding.page_id = body.page_id
    binding.mode = body.mode
    binding.training_data = body.training_data
    db.add(binding)
    await db.flush()
    await record_audit(
        db, "inbox.faq_updated", "inbox_faq_binding", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(binding.id),
        context={"category": body.conversation_category, "mode": body.mode},
    )
    return {"id": str(binding.id), "mode": binding.mode, "conversation_category": binding.conversation_category}
