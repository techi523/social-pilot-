"""Approval + scheduling + campaign endpoints:

  /api/v1/campaigns                    - campaign CRUD
  /api/v1/approvals/pending            - reviewer queue
  /api/v1/approvals/history/{id}       - full per-content trail
  /api/v1/content/{id}/submit|approve|reject|request-changes
  /api/v1/content/{id}/schedule        - create/update schedule
  /api/v1/content/{id}/unschedule
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import OrgContext, get_org_context, require_permission
from app.content.models import ContentStatus, GeneratedContent
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.social_accounts.models import SocialPage
from app.workflows import approvals as approval_flow
from app.workflows.models import (
    ApprovalAction,
    ApprovalHistory,
    Campaign,
    CampaignStatus,
    ScheduleSlot,
    ScheduleStatus,
)

router = APIRouter(tags=["workflows"])

camps = APIRouter(prefix="/campaigns", tags=["campaigns"])
approval_router = APIRouter(prefix="/approvals", tags=["approvals"])


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    objective: str | None = Field(default=None, max_length=80)
    page_id: uuid.UUID | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    metadata_json: dict | None = None


class CampaignPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=200)
    objective: str | None = Field(default=None, max_length=80)
    status: CampaignStatus | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=2000)


class ScheduleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_id: uuid.UUID
    scheduled_at: datetime
    timezone: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=160)


def _campaign_json(c: Campaign) -> dict:
    return {
        "id": str(c.id),
        "organization_id": str(c.organization_id),
        "page_id": str(c.page_id) if c.page_id else None,
        "name": c.name,
        "objective": c.objective,
        "status": c.status.value,
        "start_date": c.start_date.isoformat() if c.start_date else None,
        "end_date": c.end_date.isoformat() if c.end_date else None,
        "metadata_json": c.metadata_json,
        "created_at": c.created_at.isoformat(),
    }


def _content_json(c: GeneratedContent) -> dict:
    return {
        "id": str(c.id),
        "status": c.status.value,
        "kind": c.kind.value,
        "page_id": str(c.page_id) if c.page_id else None,
        "title": c.title,
        "body": c.body,
        "created_at": c.created_at.isoformat(),
    }


async def _load_campaign(db, campaign_id: uuid.UUID, org_id: uuid.UUID) -> Campaign:
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None or campaign.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@camps.post("", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    body: CampaignCreate,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if body.page_id is not None:
        page = await db.get(SocialPage, body.page_id)
        if page is None or page.organization_id != ctx.organization.id:
            raise HTTPException(status_code=404, detail="Page not found")
    if body.start_date and body.end_date and body.end_date < body.start_date:
        raise HTTPException(status_code=422, detail="Campaign end_date must be after start_date")
    campaign = Campaign(
        organization_id=ctx.organization.id,
        page_id=body.page_id,
        created_by=ctx.user.id,
        name=body.name.strip(),
        objective=body.objective,
        start_date=body.start_date,
        end_date=body.end_date,
        metadata_json=body.metadata_json,
    )
    db.add(campaign)
    await db.flush()
    await record_audit(
        db, "campaign.created", "campaign", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(campaign.id), context={"name": campaign.name},
    )
    return _campaign_json(campaign)


@camps.get("")
async def list_campaigns(
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
    campaign_status: CampaignStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(Campaign).where(Campaign.organization_id == ctx.organization.id)
    count_q = select(func.count(Campaign.id)).where(Campaign.organization_id == ctx.organization.id)
    if campaign_status:
        q, count_q = (
            q.where(Campaign.status == campaign_status),
            count_q.where(Campaign.status == campaign_status),
        )
    total = await db.scalar(count_q)
    rows = (
        (await db.execute(q.order_by(Campaign.created_at.desc()).limit(limit).offset(offset)))
        .scalars().all()
    )
    return {"total": int(total or 0), "limit": limit, "offset": offset, "items": [_campaign_json(c) for c in rows]}


@camps.get("/{campaign_id}")
async def get_campaign(
    campaign_id: uuid.UUID,
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return _campaign_json(await _load_campaign(db, campaign_id, ctx.organization.id))


@camps.patch("/{campaign_id}")
async def patch_campaign(
    campaign_id: uuid.UUID,
    body: CampaignPatch,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, campaign_id, ctx.organization.id)
    if body.name is not None:
        campaign.name = body.name.strip()
    if body.objective is not None:
        campaign.objective = body.objective
    if body.status is not None:
        campaign.status = body.status
    if body.start_date is not None:
        campaign.start_date = body.start_date
    if body.end_date is not None:
        campaign.end_date = body.end_date
    if campaign.start_date and campaign.end_date and campaign.end_date < campaign.start_date:
        raise HTTPException(status_code=422, detail="Campaign end_date must be after start_date")
    await db.flush()
    return _campaign_json(campaign)


class ContentRefBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_ids: list[uuid.UUID]


@camps.post("/{campaign_id}/content")
async def attach_content(
    campaign_id: uuid.UUID,
    body: ContentRefBody,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, campaign_id, ctx.organization.id)
    if len(body.content_ids) > 100:
        raise HTTPException(status_code=422, detail="Attach up to 100 items at a time")
    attached = []
    for cid in body.content_ids:
        content = await db.get(GeneratedContent, cid)
        if content is None or content.organization_id != ctx.organization.id:
            raise HTTPException(status_code=404, detail=f"Content {cid} not found")
        content.campaign_id = campaign.id
        attached.append(str(cid))
    await db.flush()
    return {"campaign_id": str(campaign.id), "attached": attached}


# --- Approvals -------------------------------------------------------


@approval_router.get("/pending")
async def pending_approvals(
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(GeneratedContent).where(
        GeneratedContent.organization_id == ctx.organization.id,
        GeneratedContent.status == ContentStatus.PENDING_APPROVAL,
        GeneratedContent.deleted_at.is_(None),
    )
    count_q = select(func.count(GeneratedContent.id)).where(
        GeneratedContent.organization_id == ctx.organization.id,
        GeneratedContent.status == ContentStatus.PENDING_APPROVAL,
        GeneratedContent.deleted_at.is_(None),
    )
    total = await db.scalar(count_q)
    rows = (
        (await db.execute(q.order_by(GeneratedContent.created_at.asc()).limit(limit).offset(offset)))
        .scalars().all()
    )
    return {"total": int(total or 0), "limit": limit, "offset": offset, "items": [_content_json(c) for c in rows]}


@approval_router.get("/history/{content_id}")
async def approval_history(
    content_id: uuid.UUID,
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(ApprovalHistory)
        .where(
            ApprovalHistory.content_id == content_id,
            ApprovalHistory.organization_id == ctx.organization.id,
        )
        .order_by(ApprovalHistory.created_at.asc())
    )
    rows = res.scalars().all()
    return {
        "content_id": str(content_id),
        "items": [
            {
                "action": h.action.value,
                "note": h.note,
                "actor_user_id": str(h.actor_user_id) if h.actor_user_id else None,
                "created_at": h.created_at.isoformat(),
            }
            for h in rows
        ],
    }


@router.post("/content/{content_id}/submit")
async def submit_content(
    content_id: uuid.UUID,
    body: DecisionBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_SUBMIT_APPROVAL)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await approval_flow.submit_for_approval(
        db,
        ctx=ctx,
        permission_ok=True,
        content_id=content_id,
        note=(body.note if body else None),
    )
    return {"id": str(content.id), "status": content.status.value}


@router.post("/content/{content_id}/approve")
async def approve_content(
    content_id: uuid.UUID,
    body: DecisionBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await approval_flow.approve(db, ctx=ctx, content_id=content_id, note=(body.note if body else None))
    return {"id": str(content.id), "status": content.status.value}


@router.post("/content/{content_id}/reject")
async def reject_content(
    content_id: uuid.UUID,
    body: DecisionBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await approval_flow.reject(db, ctx=ctx, content_id=content_id, note=(body.note if body else ""))
    return {"id": str(content.id), "status": content.status.value}


@router.post("/content/{content_id}/request-changes")
async def request_changes_content(
    content_id: uuid.UUID,
    body: DecisionBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await approval_flow.request_changes(db, ctx=ctx, content_id=content_id, note=(body.note if body else ""))
    return {"id": str(content.id), "status": content.status.value}


# --- Scheduling ------------------------------------------------------


async def _load_content_any_status(db, content_id: uuid.UUID, org_id: uuid.UUID) -> GeneratedContent:
    content = await db.get(GeneratedContent, content_id)
    if content is None or content.organization_id != org_id or content.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Content not found")
    return content


def _valid_scheduled_at(scheduled_at: datetime) -> datetime | None:
    now = datetime.now(UTC)
    if scheduled_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="scheduled_at must include a timezone offset")
    return scheduled_at


@router.get("/content/{content_id}/schedule")
async def get_schedule(
    content_id: uuid.UUID,
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await _load_content_any_status(db, content_id, ctx.organization.id)
    res = await db.execute(
        select(ScheduleSlot).where(
            ScheduleSlot.content_id == content.id,
            ScheduleSlot.status.notin_([ScheduleStatus.CANCELLED]),
        )
    )
    slot = res.scalar_one_or_none()
    if slot is None:
        return {"scheduled": False}
    return {
        "scheduled": True,
        "schedule_id": str(slot.id),
        "status": slot.status.value,
        "page_id": str(slot.page_id),
        "scheduled_at": slot.scheduled_at.isoformat(),
        "timezone": slot.timezone,
        "published_external_post_id": slot.published_external_post_id,
        "published_at": slot.published_at.isoformat() if slot.published_at else None,
        "failure_reason": slot.failure_reason,
    }


@router.post("/content/{content_id}/schedule", status_code=status.HTTP_201_CREATED)
async def schedule_content(
    content_id: uuid.UUID,
    body: ScheduleBody,
    ctx: OrgContext = Depends(require_permission(Permission.PUBLISH_SCHEDULE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    content = await _load_content_any_status(db, content_id, ctx.organization.id)
    if content.status not in (ContentStatus.APPROVED, ContentStatus.SCHEDULED):
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} must be approved before scheduling"
        )
    scheduled_at = _valid_scheduled_at(body.scheduled_at)
    if scheduled_at < datetime.now(UTC) - timedelta(minutes=2):
        raise HTTPException(status_code=422, detail="scheduled_at is in the past")
    page = await db.get(SocialPage, body.page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    if not page.is_selected:
        raise HTTPException(status_code=409, detail="Page is not selected for publishing")

    key = body.idempotency_key or f"post:{content.id}:page:{body.page_id}"
    res = await db.execute(
        select(ScheduleSlot).where(
            ScheduleSlot.organization_id == ctx.organization.id,
            ScheduleSlot.idempotency_key == key,
        )
    )
    existing = res.scalar_one_or_none()
    if existing is not None and existing.status != ScheduleStatus.CANCELLED:
        return {
            "schedule_id": str(existing.id),
            "status": existing.status.value,
            "scheduled_at": existing.scheduled_at.isoformat(),
            "idempotent": True,
        }
    if existing is not None:
        existing.page_id = page.id
        existing.scheduled_at = scheduled_at
        existing.timezone = body.timezone
        existing.status = ScheduleStatus.SCHEDULED
        existing.failure_reason = None
        slot = existing
    else:
        slot = ScheduleSlot(
            organization_id=ctx.organization.id,
            content_id=content.id,
            page_id=page.id,
            created_by=ctx.user.id,
            scheduled_at=scheduled_at,
            timezone=body.timezone,
            idempotency_key=key,
        )
        db.add(slot)
    content.page_id = page.id
    content.status = ContentStatus.SCHEDULED
    await db.flush()
    await record_audit(
        db, "content.scheduled", "schedule_slot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(slot.id),
        context={"scheduled_at": scheduled_at.isoformat()},
    )
    return {"schedule_id": str(slot.id), "status": slot.status.value, "scheduled_at": scheduled_at.isoformat()}


@router.delete("/content/{content_id}/schedule", status_code=status.HTTP_204_NO_CONTENT)
async def unschedule_content(
    content_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.PUBLISH_CANCEL)),
    db: AsyncSession = Depends(get_db),
) -> None:
    content = await _load_content_any_status(db, content_id, ctx.organization.id)
    res = await db.execute(
        select(ScheduleSlot).where(
            ScheduleSlot.content_id == content.id,
            ScheduleSlot.status.notin_([ScheduleStatus.CANCELLED]),
        )
    )
    slot = res.scalar_one_or_none()
    if slot is None:
        raise HTTPException(status_code=404, detail="No active schedule for this content")
    if slot.status in (ScheduleStatus.PUBLISHED, ScheduleStatus.QUEUED):
        raise HTTPException(
            status_code=409, detail=f"Schedule in status {slot.status.value} cannot be cancelled"
        )
    slot.status = ScheduleStatus.CANCELLED
    content.status = ContentStatus.APPROVED if content.status in (ContentStatus.SCHEDULED,) else content.status
    await db.flush()
    await record_audit(
        db, "content.unscheduled", "schedule_slot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(slot.id),
    )
