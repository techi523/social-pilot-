"""Hyperlocal endpoints: /api/v1/hyperlocal

Location profiles, per-page service areas, per-location content
strategies, location-relevant content generation (no fabrication),
multi-area campaigns with a duplication guard, geographic performance
with explicit source labels, local lead tracking, and honest
recommendations.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.interfaces import AIProviderUnavailable
from app.auth.dependencies import require_permission
from app.content.models import GeneratedContent
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.hyperlocal import service as hl
from app.hyperlocal.models import (
    AreaRole,
    CampaignLocation,
    CampaignLocationRole,
    CampaignConversionEvent,
    ConversionEventType,
    GeographicCampaignMetric,
    LeadSource,
    LeadStatus,
    LocalLead,
    LocationContentStrategy,
    LocationProfile,
    MetricSource,
    PageServiceArea,
)
from app.social_accounts.models import SocialPage
from app.workflows.models import Campaign, CampaignStatus

router = APIRouter(prefix="/hyperlocal", tags=["hyperlocal"])


class LocationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    country: str = Field(default="", max_length=80)
    county: str | None = Field(default=None, max_length=120)
    town: str | None = Field(default=None, max_length=120)
    estate: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)
    radius_km: int | None = Field(default=None, ge=1, le=100)
    primary_service_area: str | None = Field(default=None, max_length=200)
    secondary_service_areas: list[str] | None = None
    excluded_areas: list[str] | None = None
    languages: list[str] | None = None
    audience_notes: str | None = Field(default=None, max_length=4000)
    is_default: bool = False


class LocationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=80)
    county: str | None = Field(default=None, max_length=120)
    town: str | None = Field(default=None, max_length=120)
    estate: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)
    radius_km: int | None = Field(default=None, ge=1, le=100)
    primary_service_area: str | None = Field(default=None, max_length=200)
    secondary_service_areas: list[str] | None = None
    excluded_areas: list[str] | None = None
    languages: list[str] | None = None
    audience_notes: str | None = Field(default=None, max_length=4000)
    is_default: bool | None = None


class AreaItem(BaseModel):
    location_profile_id: uuid.UUID
    role: AreaRole = AreaRole.SECONDARY
    priority: int = 0


class AreasPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    areas: list[AreaItem] = Field(max_length=50)


class StrategyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_profile_id: uuid.UUID | None = None
    topics: list[str] | None = None
    seasonal_opportunities: list[dict] | None = None
    local_terminology: dict | None = None
    community_notes: str | None = Field(default=None, max_length=4000)
    language: str = Field(default="en", max_length=16)


class VariantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_id: uuid.UUID
    location_profile_id: uuid.UUID
    topic: str = Field(min_length=2, max_length=500)
    objective: str | None = Field(default="engagement", max_length=80)
    tone: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default=None, max_length=16)
    post_format: str | None = Field(default="text", max_length=40)
    product_details: str | None = Field(default=None, max_length=1000)
    verified_facts: dict[str, str] | None = None


class CampaignLocationIn(BaseModel):
    location_profile_id: uuid.UUID
    role: CampaignLocationRole = CampaignLocationRole.PRIMARY
    radius_km: int | None = Field(default=None, ge=1, le=100)


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=200)
    page_id: uuid.UUID
    objective: str | None = Field(default="engagement", max_length=80)
    start_date: datetime | None = None
    end_date: datetime | None = None
    locations: list[CampaignLocationIn] = Field(min_length=1, max_length=20)


class VariantsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=2, max_length=500)
    tone: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default=None, max_length=16)
    post_format: str | None = Field(default="text", max_length=40)
    product_details: str | None = Field(default=None, max_length=1000)
    verified_facts: dict[str, str] | None = None


class LeadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    source: LeadSource = LeadSource.MANUAL
    location_label: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=4000)
    page_id: uuid.UUID | None = None
    ad_campaign_id: uuid.UUID | None = None
    organic_campaign_id: uuid.UUID | None = None


class LeadPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: LeadStatus
    message: str | None = Field(default=None, max_length=4000)


class ConversionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: ConversionEventType
    source: MetricSource = MetricSource.USER_ENTERED
    location_label: str | None = Field(default=None, max_length=200)
    value_minor: int | None = Field(default=None, ge=0)
    ad_campaign_id: uuid.UUID | None = None
    organic_campaign_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None


def _loc_json(p: LocationProfile) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "country": p.country,
        "county": p.county,
        "town": p.town,
        "estate": p.estate,
        "postal_code": p.postal_code,
        "radius_km": p.radius_km,
        "primary_service_area": p.primary_service_area,
        "secondary_service_areas": p.secondary_service_areas or [],
        "excluded_areas": p.excluded_areas or [],
        "languages": p.languages or [],
        "audience_notes": p.audience_notes,
        "is_default": p.is_default,
        "label": hl.location_label(p),
        "created_at": p.created_at.isoformat(),
    }


def _lead_json(l: LocalLead) -> dict:
    return {
        "id": str(l.id),
        "name": l.name,
        "phone": l.phone,
        "email": l.email,
        "source": l.source.value,
        "location_label": l.location_label,
        "message": l.message,
        "status": l.status.value,
        "page_id": str(l.page_id) if l.page_id else None,
        "ad_campaign_id": str(l.ad_campaign_id) if l.ad_campaign_id else None,
        "organic_campaign_id": str(l.organic_campaign_id) if l.organic_campaign_id else None,
        "created_at": l.created_at.isoformat(),
    }


# --------------------------------------------------------------------------
# Location profiles


@router.get("/locations")
async def list_locations(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(LocationProfile)
            .where(LocationProfile.organization_id == ctx.organization.id)
            .order_by(LocationProfile.is_default.desc(), LocationProfile.created_at.desc())
        )
    ).scalars().all()
    return {"items": [_loc_json(p) for p in rows]}


@router.post("/locations", status_code=status.HTTP_201_CREATED)
async def create_location(
    body: LocationIn,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    existing = (
        await db.execute(
            select(LocationProfile).where(
                LocationProfile.organization_id == ctx.organization.id,
                LocationProfile.name == body.name,
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="A location profile with that name already exists")
    if body.is_default:
        await _clear_default(db, ctx.organization.id)
    profile = LocationProfile(
        organization_id=ctx.organization.id,
        name=body.name,
        country=body.country,
        county=body.county,
        town=body.town,
        estate=body.estate,
        postal_code=body.postal_code,
        radius_km=body.radius_km,
        primary_service_area=body.primary_service_area,
        secondary_service_areas=body.secondary_service_areas,
        excluded_areas=body.excluded_areas,
        languages=body.languages or ["en"],
        audience_notes=body.audience_notes,
        is_default=body.is_default,
    )
    db.add(profile)
    await db.flush()
    await record_audit(db, "hyperlocal.location.created", "location_profile", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(profile.id))
    return _loc_json(profile)


async def _clear_default(db: AsyncSession, org_id) -> None:
    rows = (
        await db.execute(
            select(LocationProfile).where(
                LocationProfile.organization_id == org_id, LocationProfile.is_default.is_(True)
            )
        )
    ).scalars().all()
    for p in rows:
        p.is_default = False


@router.patch("/locations/{location_id}")
async def update_location(
    location_id: uuid.UUID,
    body: LocationPatch,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    profile = await _get_location(db, ctx.organization.id, location_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("is_default"):
        await _clear_default(db, ctx.organization.id)
    for key, value in data.items():
        setattr(profile, key, value)
    await db.flush()
    return _loc_json(profile)


@router.delete("/locations/{location_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_location(
    location_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> None:
    profile = await _get_location(db, ctx.organization.id, location_id)
    await db.delete(profile)
    await db.flush()


async def _get_location(db: AsyncSession, org_id, location_id) -> LocationProfile:
    try:
        return await hl.get_location(db, org_id, location_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --------------------------------------------------------------------------
# Page service areas


@router.get("/pages/{page_id}/areas")
async def get_page_areas(
    page_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        await hl.get_page(db, ctx.organization.id, page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    rows = (
        await db.execute(
            select(PageServiceArea)
            .where(PageServiceArea.page_id == page_id)
            .order_by(PageServiceArea.priority.desc(), PageServiceArea.created_at)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(a.id),
                "location_profile_id": str(a.location_profile_id) if a.location_profile_id else None,
                "area_label": a.area_label,
                "role": a.role.value,
                "priority": a.priority,
            }
            for a in rows
        ]
    }


@router.put("/pages/{page_id}/areas")
async def put_page_areas(
    page_id: uuid.UUID,
    body: AreasPut,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        await hl.get_page(db, ctx.organization.id, page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    profiles = {}
    for item in body.areas:
        profile = await _get_location(db, ctx.organization.id, item.location_profile_id)
        profiles[profile.id] = profile
    old = (
        await db.execute(select(PageServiceArea).where(PageServiceArea.page_id == page_id))
    ).scalars().all()
    for a in old:
        await db.delete(a)
    primary_count = sum(1 for item in body.areas if item.role == AreaRole.PRIMARY)
    if primary_count > 1:
        raise HTTPException(status_code=422, detail="A page can have at most one primary service area")
    for item in body.areas:
        profile = profiles[item.location_profile_id]
        db.add(
            PageServiceArea(
                organization_id=ctx.organization.id,
                page_id=page_id,
                location_profile_id=profile.id,
                area_label=hl.location_label(profile),
                role=item.role,
                priority=item.priority,
            )
        )
    await db.flush()
    return {"saved": len(body.areas)}


# --------------------------------------------------------------------------
# Per-location content strategies


@router.get("/pages/{page_id}/strategies")
async def list_strategies(
    page_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        await hl.get_page(db, ctx.organization.id, page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    rows = (
        await db.execute(
            select(LocationContentStrategy).where(LocationContentStrategy.page_id == page_id)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(s.id),
                "location_profile_id": str(s.location_profile_id) if s.location_profile_id else None,
                "topics": s.topics or [],
                "seasonal_opportunities": s.seasonal_opportunities or [],
                "local_terminology": s.local_terminology or {},
                "community_notes": s.community_notes,
                "language": s.language,
            }
            for s in rows
        ]
    }


@router.put("/pages/{page_id}/strategies")
async def put_strategy(
    page_id: uuid.UUID,
    body: StrategyIn,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        await hl.get_page(db, ctx.organization.id, page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if body.location_profile_id is not None:
        await _get_location(db, ctx.organization.id, body.location_profile_id)
    existing = (
        await db.execute(
            select(LocationContentStrategy).where(
                LocationContentStrategy.page_id == page_id,
                LocationContentStrategy.location_profile_id == body.location_profile_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.topics = body.topics
        existing.seasonal_opportunities = body.seasonal_opportunities
        existing.local_terminology = body.local_terminology
        existing.community_notes = body.community_notes
        existing.language = body.language
        row = existing
    else:
        row = LocationContentStrategy(
            organization_id=ctx.organization.id,
            page_id=page_id,
            location_profile_id=body.location_profile_id,
            topics=body.topics,
            seasonal_opportunities=body.seasonal_opportunities,
            local_terminology=body.local_terminology,
            community_notes=body.community_notes,
            language=body.language,
        )
        db.add(row)
    await db.flush()
    return {"id": str(row.id), "saved": True}


# --------------------------------------------------------------------------
# Location-relevant content generation


@router.post("/generate-variant")
async def generate_variant(
    body: VariantRequest,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        page = await hl.get_page(db, ctx.organization.id, body.page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    brand_profile = page.brand_profile or {}
    try:
        result = await hl.generate_location_variant(
            db,
            organization_id=ctx.organization.id,
            page_id=body.page_id,
            location_profile_id=body.location_profile_id,
            user_id=ctx.user.id,
            brief={
                "topic": body.topic,
                "objective": body.objective,
                "tone": body.tone,
                "language": body.language,
                "post_format": body.post_format,
                "product_details": body.product_details,
                "verified_facts": body.verified_facts,
            },
            brand_profile=brand_profile,
            post_format=body.post_format or "text",
        )
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return result


# --------------------------------------------------------------------------
# Multi-area campaigns (organic)


async def _campaign_json(db: AsyncSession, campaign: Campaign) -> dict:
    locs = (
        await db.execute(
            select(CampaignLocation).where(CampaignLocation.organic_campaign_id == campaign.id)
        )
    ).scalars().all()
    return {
        "id": str(campaign.id),
        "name": campaign.name,
        "status": campaign.status.value,
        "objective": campaign.objective,
        "page_id": str(campaign.page_id) if campaign.page_id else None,
        "start_date": campaign.start_date.isoformat() if campaign.start_date else None,
        "end_date": campaign.end_date.isoformat() if campaign.end_date else None,
        "locations": [
            {
                "location_profile_id": str(l.location_profile_id) if l.location_profile_id else None,
                "role": l.role.value,
                "radius_km": l.radius_km,
            }
            for l in locs
        ],
        "created_at": campaign.created_at.isoformat(),
    }


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
async def create_campaign(
    body: CampaignCreate,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        await hl.get_page(db, ctx.organization.id, body.page_id)
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    profiles = {}
    for loc in body.locations:
        profiles[loc.location_profile_id] = await _get_location(db, ctx.organization.id, loc.location_profile_id)
    campaign = Campaign(
        organization_id=ctx.organization.id,
        page_id=body.page_id,
        created_by=ctx.user.id,
        name=body.name,
        objective=body.objective,
        status=CampaignStatus.PLANNING,
        start_date=body.start_date,
        end_date=body.end_date,
        metadata_json={"hyperlocal": True},
    )
    db.add(campaign)
    await db.flush()
    for loc in body.locations:
        db.add(
            CampaignLocation(
                organization_id=ctx.organization.id,
                organic_campaign_id=campaign.id,
                location_profile_id=loc.location_profile_id,
                role=loc.role,
                radius_km=loc.radius_km,
            )
        )
    await db.flush()
    await record_audit(db, "hyperlocal.campaign.created", "campaign", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(campaign.id))
    return await _campaign_json(db, campaign)


@router.get("/campaigns")
async def list_campaigns(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(Campaign)
            .where(Campaign.organization_id == ctx.organization.id, Campaign.metadata_json["hyperlocal"].as_boolean().is_(True))
            .order_by(Campaign.created_at.desc())
            .limit(100)
        )
    ).scalars().all()
    items = []
    for c in rows:
        items.append(await _campaign_json(db, c))
    return {"items": items}


@router.get("/campaigns/{campaign_id}")
async def get_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    data = await _campaign_json(db, campaign)
    variants = (
        await db.execute(
            select(GeneratedContent).where(
                GeneratedContent.organization_id == ctx.organization.id,
                GeneratedContent.brief["campaign_id"].astext == str(campaign.id),
            )
        )
    ).scalars().all()
    data["variants"] = [
        {
            "id": str(c.id),
            "title": c.title,
            "body": c.body,
            "hashtags": c.hashtags or [],
            "status": c.status.value,
            "location": (c.brief or {}).get("location", {}).get("label"),
        }
        for c in variants
    ]
    return data


async def _load_campaign(db: AsyncSession, org_id, campaign_id) -> Campaign:
    campaign = await db.get(Campaign, campaign_id)
    if campaign is None or campaign.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


@router.post("/campaigns/{campaign_id}/generate-variants")
async def generate_variants(
    campaign_id: uuid.UUID,
    body: VariantsRequest,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await hl.generate_campaign_variants(
            db,
            organization_id=ctx.organization.id,
            organic_campaign_id=campaign_id,
            user_id=ctx.user.id,
            brief={
                "topic": body.topic,
                "tone": body.tone,
                "language": body.language,
                "product_details": body.product_details,
                "verified_facts": body.verified_facts,
            },
            post_format=body.post_format or "text",
        )
    except hl.NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except AIProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/campaigns/{campaign_id}/pause")
async def pause_campaign(
    campaign_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    campaign = await _load_campaign(db, ctx.organization.id, campaign_id)
    campaign.status = CampaignStatus.PAUSED
    await db.flush()
    return await _campaign_json(db, campaign)


@router.post("/pause-all")
async def pause_all(
    ctx=Depends(require_permission(Permission.CONTENT_APPROVE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(Campaign).where(
                Campaign.organization_id == ctx.organization.id,
                Campaign.status.in_([CampaignStatus.ACTIVE, CampaignStatus.PLANNING]),
            )
        )
    ).scalars().all()
    for c in rows:
        c.status = CampaignStatus.PAUSED
    await db.flush()
    return {"organic_paused": len(rows)}


# --------------------------------------------------------------------------
# Geographic performance (source-labelled)


@router.get("/performance")
async def performance(
    ctx=Depends(require_permission(Permission.ANALYTICS_VIEW)),
    db: AsyncSession = Depends(get_db),
    ad_campaign_id: uuid.UUID | None = Query(default=None),
    organic_campaign_id: uuid.UUID | None = Query(default=None),
    page_id: uuid.UUID | None = Query(default=None),
) -> dict:
    return await hl.performance_rows(
        db,
        ctx.organization.id,
        ad_campaign_id=ad_campaign_id,
        organic_campaign_id=organic_campaign_id,
        page_id=page_id,
    )


# --------------------------------------------------------------------------
# Local leads


@router.get("/leads")
async def list_leads(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
    lead_status: LeadStatus | None = Query(default=None),
    limit: int = Query(default=100, le=500),
) -> dict:
    q = select(LocalLead).where(LocalLead.organization_id == ctx.organization.id)
    if lead_status:
        q = q.where(LocalLead.status == lead_status)
    rows = (await db.execute(q.order_by(LocalLead.created_at.desc()).limit(limit))).scalars().all()
    return {"items": [_lead_json(l) for l in rows]}


@router.post("/leads", status_code=status.HTTP_201_CREATED)
async def create_lead(
    body: LeadIn,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if body.page_id:
        try:
            await hl.get_page(db, ctx.organization.id, body.page_id)
        except hl.NotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    lead = LocalLead(
        organization_id=ctx.organization.id,
        page_id=body.page_id,
        ad_campaign_id=body.ad_campaign_id,
        organic_campaign_id=body.organic_campaign_id,
        name=body.name,
        phone=body.phone,
        email=body.email,
        source=body.source,
        location_label=body.location_label,
        message=body.message,
        status=LeadStatus.NEW,
    )
    db.add(lead)
    await db.flush()
    await record_audit(db, "hyperlocal.lead.created", "local_lead", actor_user_id=ctx.user.id,
                       organization_id=ctx.organization.id, resource_id=str(lead.id))
    return _lead_json(lead)


@router.patch("/leads/{lead_id}")
async def update_lead(
    lead_id: uuid.UUID,
    body: LeadPatch,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    lead = await db.get(LocalLead, lead_id)
    if lead is None or lead.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.status = body.status
    if body.message is not None:
        lead.message = body.message
    await db.flush()
    return _lead_json(lead)


@router.post("/conversions", status_code=status.HTTP_201_CREATED)
async def create_conversion(
    body: ConversionIn,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    event = CampaignConversionEvent(
        organization_id=ctx.organization.id,
        ad_campaign_id=body.ad_campaign_id,
        organic_campaign_id=body.organic_campaign_id,
        lead_id=body.lead_id,
        event_type=body.event_type,
        source=body.source,
        location_label=body.location_label,
        value_minor=body.value_minor,
        occurred_at=datetime.utcnow(),
    )
    db.add(event)
    await db.flush()
    return {"id": str(event.id), "saved": True}


@router.get("/conversions")
async def list_conversions(
    ctx=Depends(require_permission(Permission.ANALYTICS_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            select(CampaignConversionEvent)
            .where(CampaignConversionEvent.organization_id == ctx.organization.id)
            .order_by(CampaignConversionEvent.created_at.desc())
            .limit(200)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(e.id),
                "event_type": e.event_type.value,
                "source": e.source.value,
                "location_label": e.location_label,
                "value_minor": e.value_minor,
                "ad_campaign_id": str(e.ad_campaign_id) if e.ad_campaign_id else None,
                "organic_campaign_id": str(e.organic_campaign_id) if e.organic_campaign_id else None,
                "lead_id": str(e.lead_id) if e.lead_id else None,
                "occurred_at": e.occurred_at.isoformat() if e.occurred_at else None,
            }
            for e in rows
        ]
    }


# --------------------------------------------------------------------------
# Recommendations + overview


@router.get("/recommendations")
async def get_recommendations(
    ctx=Depends(require_permission(Permission.ANALYTICS_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await hl.recommendations(db, ctx.organization.id)


@router.get("/overview")
async def get_overview(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await hl.overview(db, ctx.organization.id)
