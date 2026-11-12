"""Publishing endpoints: /api/v1/publish"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import OrgContext, get_org_context, require_permission
from app.content.models import ContentStatus, GeneratedContent
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.core.rate_limit import enforce_rate_limit
from app.social_accounts.models import SocialPage
from app.workflows.models import ScheduleSlot, ScheduleStatus

router = APIRouter(prefix="/publish", tags=["publishing"])


class PublishNowBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_id: uuid.UUID


def _slot_json(slot: ScheduleSlot, content: GeneratedContent | None) -> dict:
    return {
        "schedule_id": str(slot.id),
        "content_id": str(slot.content_id),
        "page_id": str(slot.page_id),
        "status": slot.status.value,
        "scheduled_at": slot.scheduled_at.isoformat(),
        "published_external_post_id": slot.published_external_post_id,
        "published_at": slot.published_at.isoformat() if slot.published_at else None,
        "failure_reason": slot.failure_reason,
        "content_preview": (content.body[:120] if content and content.body else None),
    }


@router.post("/now", status_code=status.HTTP_202_ACCEPTED)
async def publish_now(
    body: dict,
    request: Request,
    ctx: OrgContext = Depends(require_permission(Permission.PUBLISH_NOW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Immediately publish approved content (foreground scheduling then tick)."""
    await enforce_rate_limit(request, bucket="publish-now", limit=20, window_seconds=60)
    content_id = body.get("content_id")
    page_id = body.get("page_id")
    if not content_id or not page_id:
        raise HTTPException(status_code=422, detail="content_id and page_id are required")
    try:
        cid = uuid.UUID(str(content_id))
        pid = uuid.UUID(str(page_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="content_id/page_id must be UUIDs")

    content = await db.get(GeneratedContent, cid)
    if content is None or content.organization_id != ctx.organization.id or content.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Content not found")
    if content.status not in (ContentStatus.APPROVED, ContentStatus.SCHEDULED):
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} must be approved before publishing"
        )
    page = await db.get(SocialPage, pid)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    if not page.is_selected:
        raise HTTPException(status_code=409, detail="Page is not selected for publishing")

    slot = ScheduleSlot(
        organization_id=ctx.organization.id,
        content_id=content.id,
        page_id=page.id,
        created_by=ctx.user.id,
        scheduled_at=datetime.now(UTC) + timedelta(seconds=2),
        idempotency_key=f"now:{content.id}:{uuid.uuid4().hex[:10]}",
    )
    slot.status = ScheduleStatus.SCHEDULED
    db.add(slot)
    content.page_id = page.id
    content.status = ContentStatus.SCHEDULED
    await db.flush()
    await record_audit(
        db, "publish.now_requested", "schedule_slot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(slot.id), context={"page_id": str(page.id)},
    )

    from app.worker import celery_app

    celery_app.send_task("content.schedule_tick")
    return {"schedule_id": str(slot.id), "status": slot.status.value, "scheduled_at": slot.scheduled_at.isoformat()}


@router.get("/history")
async def publish_history(
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
    status_filter: ScheduleStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(ScheduleSlot).where(ScheduleSlot.organization_id == ctx.organization.id)
    count_q = select(func.count(ScheduleSlot.id)).where(
        ScheduleSlot.organization_id == ctx.organization.id
    )
    if status_filter:
        q, count_q = q.where(ScheduleSlot.status == status_filter), count_q.where(ScheduleSlot.status == status_filter)
    total = await db.scalar(count_q)
    rows = (
        (await db.execute(q.order_by(ScheduleSlot.created_at.desc()).limit(limit).offset(offset)))
        .scalars().all()
    )
    contents = {
        c.id: c
        for c in (
            await db.execute(
                select(GeneratedContent).where(
                    GeneratedContent.id.in_([s.content_id for s in rows]),
                    GeneratedContent.organization_id == ctx.organization.id,
                )
            )
        ).scalars()
    }
    return {
        "total": int(total or 0),
        "limit": limit,
        "offset": offset,
        "items": [_slot_json(s, contents.get(s.content_id)) for s in rows],
    }


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_schedule(
    schedule_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.PUBLISH_NOW)),
    db: AsyncSession = Depends(get_db),
) -> None:
    slot = await db.get(ScheduleSlot, schedule_id)
    if slot is None or slot.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if slot.status not in (ScheduleStatus.SCHEDULED, ScheduleStatus.QUEUED):
        raise HTTPException(status_code=409, detail="Only scheduled or queued slots can be cancelled")
    slot.status = ScheduleStatus.CANCELLED
    slot.failure_reason = "Cancelled by user"
    content = await db.get(GeneratedContent, slot.content_id)
    if content and content.status == ContentStatus.SCHEDULED:
        content.status = ContentStatus.APPROVED
    await record_audit(
        db, "publish.cancelled", "schedule_slot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(slot.id),
    )


@router.patch("/{schedule_id}")
async def reschedule(
    schedule_id: uuid.UUID,
    body: dict,
    ctx: OrgContext = Depends(require_permission(Permission.PUBLISH_NOW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    slot = await db.get(ScheduleSlot, schedule_id)
    if slot is None or slot.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if slot.status not in (ScheduleStatus.SCHEDULED, ScheduleStatus.QUEUED):
        raise HTTPException(status_code=409, detail="Only scheduled or queued slots can be rescheduled")
    scheduled_at = body.get("scheduled_at")
    if not scheduled_at:
        raise HTTPException(status_code=422, detail="scheduled_at is required")
    try:
        slot.scheduled_at = datetime.fromisoformat(scheduled_at)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid scheduled_at (expected ISO datetime)")
    await record_audit(
        db, "publish.rescheduled", "schedule_slot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(slot.id),
        context={"scheduled_at": slot.scheduled_at.isoformat()},
    )
    return {"schedule_id": str(slot.id), "scheduled_at": slot.scheduled_at.isoformat()}
