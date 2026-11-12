"""Meta Ads endpoints: /api/v1/ads

Authorization-gated: connect accounts only when the platform has Meta
Marketing API access; launch only after explicit human approval and
budget confirmation; enforce spending limits; pause-all for emergencies.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ads import service as ads_service
from app.ads.meta_client import ads_configured, get_ads_client, unconfigured_reason
from app.ads.models import (
    AdAccountStatus,
    AdCampaignStatus,
    AdObjective,
    AdvertisingAccount,
    AdvertisingAdSet,
    AdvertisingApprovalRecord,
    AdvertisingBudgetLimit,
    AdvertisingCampaign,
    BudgetMode,
    BudgetScope,
    ApprovalDecision,
)
from app.auth.dependencies import require_permission
from app.content.models import GeneratedContent
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.ads.service import LaunchBlocked
from app.social_accounts.models import SocialPage

router = APIRouter(prefix="/ads", tags=["ads"])


class AccountConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_account_id: str = Field(min_length=3, max_length=100)
    name: str = Field(default="", max_length=200)
    currency: str = Field(default="USD", max_length=8)


class AdSetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    daily_budget_minor: int | None = Field(default=None, ge=1)
    lifetime_budget_minor: int | None = Field(default=None, ge=1)
    optimization_goal: str | None = Field(default=None, max_length=80)
    targeting: dict | None = None


class CreativeIn(BaseModel):
    content_id: uuid.UUID | None = None
    page_id: uuid.UUID | None = None
    format: str = Field(default="text", max_length=40)
    body: str = Field(min_length=1, max_length=2000)
    headline: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=500)
    media_asset_id: uuid.UUID | None = None


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    account_id: uuid.UUID
    page_id: uuid.UUID | None = None
    objective: AdObjective = AdObjective.OUTCOME_TRAFFIC
    special_ad_category: str | None = Field(default=None, max_length=80)
    budget_mode: BudgetMode = BudgetMode.DAILY
    budget_minor: int = Field(ge=1, le=10_000_000_000)
    currency: str = Field(default="USD", max_length=8)
    start_date: datetime | None = None
    end_date: datetime | None = None
    locations: list[dict] = Field(default_factory=list, max_length=20)
    adsets: list[AdSetIn] = Field(default_factory=list, max_length=10)
    creative: CreativeIn | None = None


class BudgetConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_minor: int = Field(ge=1)


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class BudgetLimitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: BudgetScope
    ad_account_id: uuid.UUID | None = None
    ad_campaign_id: uuid.UUID | None = None
    daily_limit_minor: int | None = Field(default=None, ge=1)
    monthly_limit_minor: int | None = Field(default=None, ge=1)
    currency: str = Field(default="USD", max_length=8)
    note: str | None = Field(default=None, max_length=1000)


def _account_json(a: AdvertisingAccount) -> dict:
    return {
        "id": str(a.id),
        "external_account_id": a.external_account_id,
        "name": a.name,
        "currency": a.currency,
        "status": a.status.value,
        "connected_at": a.connected_at.isoformat(),
    }


def _serialize_campaign(c: AdvertisingCampaign) -> dict:
    return {
        "id": str(c.id),
        "organization_id": str(c.organization_id),
        "account_id": str(c.account_id),
        "page_id": str(c.page_id) if c.page_id else None,
        "name": c.name,
        "objective": c.objective.value,
        "special_ad_category": c.special_ad_category,
        "status": c.status.value,
        "budget_mode": c.budget_mode.value,
        "budget_minor": c.budget_minor,
        "currency": c.currency,
        "start_date": c.start_date.isoformat() if c.start_date else None,
        "end_date": c.end_date.isoformat() if c.end_date else None,
        "locations": c.locations_snapshot or [],
        "budget_confirmed": c.budget_confirmed,
        "spent_minor": c.spent_minor,
        "meta_campaign_id": c.meta_campaign_id,
        "launched_at": c.launched_at.isoformat() if c.launched_at else None,
        "launch_error": c.launch_error,
        "created_at": c.created_at.isoformat(),
    }


async def _load_campaign(db: AsyncSession, org_id, campaign_id) -> AdvertisingCampaign:
    try:
        return await ads_service.get_campaign(db, org_id, campaign_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Advertising campaign not found")


async def _get_page(db: AsyncSession, org_id, page_id) -> SocialPage:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Page not found")
    return page


@router.get("/status")
async def ads_status(ctx=Depends(require_permission(Permission.PAGE_VIEW))) -> dict:
    client_available = get_ads_client() is not None
    return {
        "platform_configured": ads_configured(),
        "client_available": client_available,
        "explanation": (
            "Meta Marketing API access authorized: paid geographic targeting available."
            if client_available
            else unconfigured_reason()
        ),
    }


@router.get("/accounts", response_model=None)
async def list_accounts(ctx=Depends(require_permission(Permission.PAGE_VIEW)), db: AsyncSession = Depends(get_db)) -> dict:
    rows = (
        await db.execute(
            select(AdvertisingAccount)
            .where(AdvertisingAccount.organization_id == ctx.organization.id, AdvertisingAccount.disconnected_at.is_(None))
            .order_by(AdvertisingAccount.connected_at.desc())
        )
    ).scalars().all()
    return {"items": [_account_json(a) for a in rows]}


@router.post("/accounts", status_code=status.HTTP_201_CREATED)
async def connect_account(
    body: AccountConnect,
    ctx=Depends(require_permission(Permission.PAGE_CONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    client = get_ads_client()
    if client is None:
        raise HTTPException(status_code=503, detail=unconfigured_reason())
    try:
        available = await client.fetch_ad_accounts()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Meta Marketing API unreachable: {str(exc)[:300]}")
    match = next((a for a in available if a["external_account_id"] == body.external_account_id), None)
    if match is None:
        raise HTTPException(
            status_code=404,
            detail="That ad account is not accessible with the authorized token. Check permissions_ads scope.",
        )
    existing = (
        await db.execute(
            select(AdvertisingAccount).where(
                AdvertisingAccount.organization_id == ctx.organization.id,
                AdvertisingAccount.external_account_id == body.external_account_id,
                AdvertisingAccount.disconnected_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return _account_json(existing)
    account = AdvertisingAccount(
        organization_id=ctx.organization.id,
        connected_by_user_id=ctx.user.id,
        external_account_id=body.external_account_id,
        name=body.name or match["name"],
        currency=match["currency"],
        meta_permissions=["ads_management"],
    )
    db.add(account)
    await db.flush()
    await record_audit(db, "ads.account.connected", "advertising_account", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(account.id))
    return _account_json(account)


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_account(
    account_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_DISCONNECT)),
    db: AsyncSession = Depends(get_db),
) -> None:
    account = await db.get(AdvertisingAccount, account_id)
    if account is None or account.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Advertising account not found")
    account.disconnected_at = datetime.now(timezone.utc)
    account.status = AdAccountStatus.REVOKED
    await db.flush()


@router.get("/budget-limits")
async def list_budget_limits(ctx=Depends(require_permission(Permission.PAGE_VIEW)), db: AsyncSession = Depends(get_db)) -> dict:
    rows = (
        await db.execute(
            select(AdvertisingBudgetLimit).where(AdvertisingBudgetLimit.organization_id == ctx.organization.id)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(l.id),
                "scope": l.scope.value,
                "ad_account_id": str(l.ad_account_id) if l.ad_account_id else None,
                "ad_campaign_id": str(l.ad_campaign_id) if l.ad_campaign_id else None,
                "daily_limit_minor": l.daily_limit_minor,
                "monthly_limit_minor": l.monthly_limit_minor,
                "currency": l.currency,
                "note": l.note,
            }
            for l in rows
        ]
    }


@router.post("/budget-limits", status_code=status.HTTP_201_CREATED)
async def create_budget_limit(
    body: BudgetLimitIn,
    ctx=Depends(require_permission(Permission.BILLING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    limit = AdvertisingBudgetLimit(
        organization_id=ctx.organization.id,
        scope=body.scope,
        ad_account_id=body.ad_account_id,
        ad_campaign_id=body.ad_campaign_id,
        daily_limit_minor=body.daily_limit_minor,
        monthly_limit_minor=body.monthly_limit_minor,
        currency=body.currency,
        note=body.note,
    )
    db.add(limit)
    await db.flush()
    await record_audit(db, "ads.budget_limit.created", "advertising_budget_limit", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(limit.id))
    return {"id": str(limit.id)}


@router.delete("/budget-limits/{limit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget_limit(
    limit_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.BILLING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    limit = await db.get(AdvertisingBudgetLimit, limit_id)
    if limit is None or limit.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Budget limit not found")
    await db.delete(limit)
    await db.flush()


@router.get("/campaigns")
async def list_campaigns(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
    status_filter: AdCampaignStatus | None = None,
) -> dict:
    q = select(AdvertisingCampaign).where(AdvertisingCampaign.organization_id == ctx.organization.id)
    if status_filter:
        q = q.where(AdvertisingCampaign.status == status_filter)
    rows = (await db.execute(q.order_by(AdvertisingCampaign.created_at.desc()))).scalars().all()
    return {"items": [_serialize_campaign(c) for c in rows]}


@router.get("/campaigns/{campaign_id}")
async def get_campaign_detail(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    adsets = (
        await db.execute(select(AdvertisingAdSet).where(AdvertisingAdSet.campaign_id == campaign.id))
    ).scalars().all()
    approval = (
        await db.execute(
            select(AdvertisingApprovalRecord)
            .where(AdvertisingApprovalRecord.campaign_id == campaign.id)
            .order_by(AdvertisingApprovalRecord.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    detail = _serialize_campaign(campaign)
    detail["adsets"] = [
        {
            "id": str(s.id),
            "name": s.name,
            "daily_budget_minor": s.daily_budget_minor,
            "lifetime_budget_minor": s.lifetime_budget_minor,
            "targeting": s.targeting,
            "meta_adset_id": s.meta_adset_id,
        }
        for s in adsets
    ]
    detail["approval"] = (
        {
            "decision": approval.decision.value if approval.decision else None,
            "budget_confirmed": approval.budget_confirmed,
            "budget_minor": approval.budget_minor,
            "requested_at": approval.requested_at.isoformat(),
            "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        }
        if approval
        else None
    )
    return detail


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    body: CampaignCreate,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        account = await ads_service.get_account(db, ctx.organization.id, body.account_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Advertising account not found")
    if body.page_id:
        await _get_page(db, ctx.organization.id, body.page_id)
    if body.end_date and body.start_date and body.end_date <= body.start_date:
        raise HTTPException(status_code=422, detail="end_date must be after start_date")

    campaign = AdvertisingCampaign(
        organization_id=ctx.organization.id,
        account_id=account.id,
        page_id=body.page_id,
        created_by=ctx.user.id,
        name=body.name,
        objective=body.objective,
        special_ad_category=body.special_ad_category,
        status=AdCampaignStatus.DRAFT,
        budget_mode=body.budget_mode,
        budget_minor=body.budget_minor,
        currency=body.currency or account.currency,
        start_date=body.start_date,
        end_date=body.end_date,
        locations_snapshot=[
            {
                "location_profile_id": loc.get("location_profile_id"),
                "label": str(loc.get("label") or "area")[:200],
                "radius_km": loc.get("radius_km"),
                "latitude": loc.get("latitude"),
                "longitude": loc.get("longitude"),
            }
            for loc in body.locations
        ],
        budget_confirmed=False,
    )
    db.add(campaign)
    await db.flush()

    for s in body.adsets:
        db.add(
            AdvertisingAdSet(
                campaign_id=campaign.id,
                name=s.name,
                daily_budget_minor=s.daily_budget_minor,
                lifetime_budget_minor=s.lifetime_budget_minor,
                optimization_goal=s.optimization_goal,
                targeting=s.targeting,
            )
        )
    if body.creative:
        if body.creative.content_id:
            content = await db.get(GeneratedContent, body.creative.content_id)
            if content is None or content.organization_id != ctx.organization.id:
                raise HTTPException(status_code=404, detail="Creative content not found")
        db.add(
            AdvertisingCreative(
                campaign_id=campaign.id,
                content_id=body.creative.content_id,
                page_id=body.creative.page_id or body.page_id,
                format=body.creative.format,
                body=body.creative.body,
                headline=body.creative.headline,
                link=body.creative.link,
                media_asset_id=body.creative.media_asset_id,
            )
        )
    await db.flush()
    await record_audit(db, "ads.campaign.created", "advertising_campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id),
                       context={"budget_minor": campaign.budget_minor})
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/submit-approval")
async def submit_for_approval(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_SUBMIT_APPROVAL)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status not in (AdCampaignStatus.DRAFT, AdCampaignStatus.PENDING_APPROVAL):
        raise HTTPException(status_code=409, detail=f"Campaign in status {campaign.status.value} cannot be submitted")
    campaign.status = AdCampaignStatus.PENDING_APPROVAL
    record = AdvertisingApprovalRecord(
        organization_id=ctx.organization.id,
        campaign_id=campaign.id,
        requested_by=ctx.user.id,
        budget_confirmed=False,
        budget_minor=campaign.budget_minor,
        budget_mode=campaign.budget_mode,
    )
    db.add(record)
    await db.flush()
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/confirm-budget")
async def confirm_budget(
    campaign_id: uuid.UUID,
    body: BudgetConfirm,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if body.budget_minor != campaign.budget_minor:
        raise HTTPException(
            status_code=422,
            detail=f"Confirmation must exactly match the campaign budget ({campaign.budget_minor} minor units).",
        )
    campaign.budget_confirmed = True
    approval = (
        await db.execute(
            select(AdvertisingApprovalRecord)
            .where(AdvertisingApprovalRecord.campaign_id == campaign.id, AdvertisingApprovalRecord.decision.is_(None))
            .order_by(AdvertisingApprovalRecord.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if approval is not None:
        approval.budget_confirmed = True
        approval.budget_minor = body.budget_minor
    await db.flush()
    await record_audit(db, "ads.campaign.budget_confirmed", "advertising_campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id))
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/approve")
async def approve_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status != AdCampaignStatus.PENDING_APPROVAL:
        raise HTTPException(status_code=409, detail="Only pending_approval campaigns can be approved")
    if not campaign.budget_confirmed:
        raise HTTPException(status_code=400, detail="Budget must be explicitly confirmed before approval")
    campaign.status = AdCampaignStatus.APPROVED
    approval = (
        await db.execute(
            select(AdvertisingApprovalRecord)
            .where(AdvertisingApprovalRecord.campaign_id == campaign.id, AdvertisingApprovalRecord.decision.is_(None))
            .order_by(AdvertisingApprovalRecord.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if approval is not None:
        approval.decision = ApprovalDecision.APPROVED
        approval.decided_by = ctx.user.id
        approval.decided_at = datetime.now(timezone.utc)
    await db.flush()
    await record_audit(db, "ads.campaign.approved", "advertising_campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id))
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/reject")
async def reject_campaign(
    campaign_id: uuid.UUID,
    body: RejectIn,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status not in (AdCampaignStatus.PENDING_APPROVAL, AdCampaignStatus.APPROVED):
        raise HTTPException(status_code=409, detail="Only pending/approved campaigns can be rejected")
    campaign.status = AdCampaignStatus.REJECTED
    approval = (
        await db.execute(
            select(AdvertisingApprovalRecord)
            .where(AdvertisingApprovalRecord.campaign_id == campaign.id, AdvertisingApprovalRecord.decision.is_(None))
            .order_by(AdvertisingApprovalRecord.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if approval is not None:
        approval.decision = ApprovalDecision.REJECTED
        approval.decided_by = ctx.user.id
        approval.decided_at = datetime.now(timezone.utc)
        approval.note = body.reason
    await db.flush()
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/launch")
async def launch_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.BILLING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        campaign = await ads_service.launch_campaign(db, ctx.organization.id, campaign_id, ctx.user.id)
    except LaunchBlocked as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    await record_audit(db, "ads.campaign.launched", "advertising_campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id),
                       context={"budget_minor": campaign.budget_minor})
    return _serialize_campaign(campaign)


@router.post("/campaigns/pause-all")
async def pause_all_campaigns(
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Emergency brake: pause every active/pending ad campaign and every
    active organic hyperlocal campaign for the organization immediately."""
    from app.workflows.models import Campaign, CampaignStatus as OrganicStatus

    rows = (
        await db.execute(
            select(AdvertisingCampaign).where(
                AdvertisingCampaign.organization_id == ctx.organization.id,
                AdvertisingCampaign.status.in_([AdCampaignStatus.ACTIVE, AdCampaignStatus.PENDING_APPROVAL, AdCampaignStatus.APPROVED]),
            )
        )
    ).scalars().all()
    client = get_ads_client()
    paused = 0
    for campaign in rows:
        try:
            await ads_service.set_meta_status(campaign, client, "PAUSED")
        except Exception as exc:
            log.warning("meta pause failed for %s: %s", campaign.id, exc)
        campaign.status = AdCampaignStatus.PAUSED
        paused += 1
    organic = (
        await db.execute(
            select(Campaign).where(
                Campaign.organization_id == ctx.organization.id,
                Campaign.status == OrganicStatus.ACTIVE,
            )
        )
    ).scalars().all()
    organic_paused = 0
    for c in organic:
        c.status = OrganicStatus.PAUSED
        organic_paused += 1
    await db.flush()
    await record_audit(db, "ads.pause_all", "organization", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, context={"ads": paused, "organic": organic_paused})
    return {"ads_paused": paused, "organic_paused": organic_paused}


@router.post("/campaigns/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status not in (AdCampaignStatus.ACTIVE, AdCampaignStatus.PENDING_APPROVAL, AdCampaignStatus.APPROVED):
        raise HTTPException(status_code=409, detail=f"Campaign in status {campaign.status.value} cannot be paused")
    client = get_ads_client()
    try:
        await ads_service.set_meta_status(campaign, client, "PAUSED")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Meta pause failed: {str(exc)[:300]}")
    campaign.status = AdCampaignStatus.PAUSED
    await db.flush()
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/resume")
async def resume_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.BILLING_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status != AdCampaignStatus.PAUSED:
        raise HTTPException(status_code=409, detail="Only paused campaigns can be resumed")
    client = get_ads_client()
    try:
        await ads_service.set_meta_status(campaign, client, "ACTIVE")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Meta resume failed: {str(exc)[:300]}")
    campaign.status = AdCampaignStatus.ACTIVE
    await db.flush()
    return _serialize_campaign(campaign)


@router.post("/campaigns/{campaign_id}/stop")
async def stop_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    if campaign.status in (AdCampaignStatus.STOPPED, AdCampaignStatus.COMPLETED, AdCampaignStatus.REJECTED):
        raise HTTPException(status_code=409, detail="Campaign already finished")
    client = get_ads_client()
    if campaign.meta_campaign_id:
        try:
            await ads_service.set_meta_status(campaign, client, "ARCHIVED")
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Meta stop failed: {str(exc)[:300]}")
    campaign.status = AdCampaignStatus.STOPPED
    await db.flush()
    await record_audit(db, "ads.campaign.stopped", "advertising_campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id))
    return _serialize_campaign(campaign)


@router.get("/campaigns/{campaign_id}/insights")
async def campaign_insights(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.ANALYTICS_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        rows, note = await ads_service.sync_insights(db, ctx.organization.id, campaign_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Advertising campaign not found")
    return {
        "items": [
            {
                "location": m.location_label,
                "date": m.metric_date.isoformat(),
                "source": m.source.value,
                "reach": m.reach,
                "impressions": m.impressions,
                "engagement": m.engagement,
                "clicks": m.clicks,
                "leads": m.leads,
                "spend_minor": m.spend_minor,
                "currency": m.currency,
                "cost_per_result_minor": m.cost_per_result_minor,
            }
            for m in rows
        ],
        "note": note,
    }
