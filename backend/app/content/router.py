"""Content endpoints: /api/v1/content"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quality as rule_qc
from app.ai.registry import get_registry
from app.ai.interfaces import AIProviderUnavailable
from app.auth.dependencies import require_permission
from app.content.models import ContentKind, ContentStatus, GeneratedContent
from app.content.service import generate_post_content
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.core.rate_limit import enforce_rate_limit
from app.social_accounts.models import SocialPage

MAX_HASHTAGS = 12

router = APIRouter(prefix="/content", tags=["content"])


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_id: uuid.UUID | None = None
    topic: str = Field(min_length=2, max_length=500)
    objective: str | None = Field(default="engagement", max_length=80)
    audience: str | None = Field(default=None, max_length=500)
    tone: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default="en", max_length=16)
    post_format: str | None = Field(default="text", max_length=40)
    links: list[str] | None = None
    verified_facts: dict[str, str] | None = None
    product_details: str | None = Field(default=None, max_length=1000)


class ContentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str | None = Field(default=None, min_length=1, max_length=60000)
    hashtags: list[str] | None = None
    title: str | None = Field(default=None, max_length=300)


def _serialize(c: GeneratedContent) -> dict:
    return {
        "id": str(c.id),
        "organization_id": str(c.organization_id),
        "page_id": str(c.page_id) if c.page_id else None,
        "campaign_id": str(c.campaign_id) if c.campaign_id else None,
        "kind": c.kind.value,
        "status": c.status.value,
        "title": c.title,
        "body": c.body,
        "hashtags": c.hashtags or [],
        "language": c.language,
        "ai_provider": c.ai_provider,
        "ai_model": c.ai_model,
        "generation_meta": c.generation_meta,
        "brief": c.brief,
        "media_asset_ids": c.media_asset_ids,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


async def _get_content(db, content_id: uuid.UUID, org_id: uuid.UUID) -> GeneratedContent:
    content = await db.get(GeneratedContent, content_id)
    if content is None or content.organization_id != org_id or content.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Content not found")
    return content


@router.post("/generate")
async def generate(
    body: GenerateRequest,
    request: Request,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="content-generate", limit=30, window_seconds=60)
    if body.page_id is not None:
        page = await db.get(SocialPage, body.page_id)
        if page is None or page.organization_id != ctx.organization.id:
            raise HTTPException(status_code=404, detail="Page not found")

    brief = {
        "topic": body.topic,
        "objective": body.objective,
        "audience": body.audience,
        "tone": body.tone,
        "language": body.language,
        "links": body.links or [],
        "verified_facts": body.verified_facts or {},
        "product_details": body.product_details,
        "page": str(body.page_id) if body.page_id else None,
    }
    brand_profile = (page.brand_profile or {}) if body.page_id else {}
    strategy = (page.content_strategy or {}) if body.page_id else None

    try:
        result = await generate_post_content(
            db,
            organization_id=ctx.organization.id,
            page_id=body.page_id,
            user_id=ctx.user.id,
            brief=brief,
            brand_profile=brand_profile,
            content_strategy=strategy,
            post_format=body.post_format or "text",
        )
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return result


@router.get("")
async def list_content(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
    kind: ContentKind | None = Query(default=None),
    content_status: ContentStatus | None = Query(default=None),
    page_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(GeneratedContent).where(
        GeneratedContent.organization_id == ctx.organization.id,
        GeneratedContent.deleted_at.is_(None),
    )
    count_q = select(func.count(GeneratedContent.id)).where(
        GeneratedContent.organization_id == ctx.organization.id,
        GeneratedContent.deleted_at.is_(None),
    )
    if kind:
        q = q.where(GeneratedContent.kind == kind)
        count_q = count_q.where(GeneratedContent.kind == kind)
    if content_status:
        q = q.where(GeneratedContent.status == content_status)
        count_q = count_q.where(GeneratedContent.status == content_status)
    if page_id:
        q = q.where(GeneratedContent.page_id == page_id)
        count_q = count_q.where(GeneratedContent.page_id == page_id)

    total = await db.scalar(count_q)
    rows = (
        (await db.execute(q.order_by(GeneratedContent.created_at.desc()).limit(limit).offset(offset)))
        .scalars().all()
    )
    return {"total": int(total or 0), "limit": limit, "offset": offset, "items": [_serialize(c) for c in rows]}


@router.get("/{content_id}")
async def get_content(
    content_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return _serialize(await _get_content(db, content_id, ctx.organization.id))


@router.get("/{content_id}/quality")
async def get_content_quality(
    content_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await _get_content(db, content_id, ctx.organization.id)
    qc = rule_qc.quality_check(
        content.body,
        content.hashtags or [],
        brief=content.brief or {},
        brand={},
    )
    return {"content_id": str(content.id), "rule_qc": qc, "generation_meta": content.generation_meta}


@router.patch("/{content_id}")
async def patch_content(
    content_id: uuid.UUID,
    body: ContentPatch,
    request: Request,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="content-patch", limit=60, window_seconds=60)
    content = await _get_content(db, content_id, ctx.organization.id)
    if body.body is not None:
        content.body = body.body
    if body.hashtags is not None:
        content.hashtags = [h.strip("#")[:60] for h in body.hashtags][:MAX_HASHTAGS]
    if body.title is not None:
        content.title = body.title[:300]

    qc = rule_qc.quality_check(content.body, content.hashtags or [], brief=content.brief or {}, brand={})
    content.content_hash = qc["content_hash"]
    metadata = dict(content.generation_meta or {})
    metadata["manual_edit_qc"] = qc
    content.generation_meta = metadata

    # Editing invalidates prior approval state (approval workflow re-affirms in M6)
    if content.status in (ContentStatus.APPROVED, ContentStatus.PENDING_APPROVAL):
        content.status = ContentStatus.CHANGES_REQUESTED
        await record_audit(
            db, "content.edit_invalidated_approval", "generated_content",
            actor_user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            resource_id=str(content.id),
        )
    await db.flush()
    return _serialize(content)


@router.delete("/{content_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_content(
    content_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    content = await _get_content(db, content_id, ctx.organization.id)
    if content.status == ContentStatus.PUBLISHED:
        raise HTTPException(status_code=409, detail="Published content cannot be deleted; it is part of publishing history")
    content.deleted_at = await _now()
    await record_audit(
        db, "content.deleted", "generated_content",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(content.id),
    )


@router.post("/{content_id}/regenerate")
async def regenerate_content(
    content_id: uuid.UUID,
    request: Request,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="content-regenerate", limit=20, window_seconds=60)
    content = await _get_content(db, content_id, ctx.organization.id)
    page = await db.get(SocialPage, content.page_id) if content.page_id else None
    try:
        result = await generate_post_content(
            db,
            organization_id=ctx.organization.id,
            page_id=content.page_id,
            user_id=ctx.user.id,
            brief=content.brief or {"topic": content.title or "Post"},
            brand_profile=(page.brand_profile or {}) if page else {},
            content_strategy=(page.content_strategy or {}) if page else None,
            post_format=(content.generation_meta or {}).get("format", "text"),
        )
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return result


async def _now():
    from datetime import UTC, datetime

    return datetime.now(UTC)
