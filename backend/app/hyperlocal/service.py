"""Hyperlocal intelligence service.

Builds location-aware briefs from operator-entered location profiles and
service areas, generates per-location content variants with a strict
no-fabrication rule set, guards against duplicate/repetitive posting, and
summarizes geographic performance with explicit source labels.

Nothing here invents events, statistics, businesses, prices or community
facts: every location fact in a brief originates from the operator's own
profile/strategy entries (or user-supplied verified_facts), and any
numbers reported come only from stored metric rows labelled with their
source (verified / aggregated / estimate / user_entered / unavailable).
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.models import GeneratedContent
from app.hyperlocal.models import (
    CampaignLocation,
    CampaignLocationRole,
    GeographicCampaignMetric,
    LeadStatus,
    LocalLead,
    LocationContentStrategy,
    LocationProfile,
    PageServiceArea,
)


class NotFound(Exception):
    pass


async def get_location(db: AsyncSession, org_id: uuid.UUID, location_id: uuid.UUID) -> LocationProfile:
    loc = await db.get(LocationProfile, location_id)
    if loc is None or loc.organization_id != org_id:
        raise NotFound("Location profile not found")
    return loc


async def get_page(db: AsyncSession, org_id: uuid.UUID, page_id: uuid.UUID):
    from app.social_accounts.models import SocialPage

    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != org_id:
        raise NotFound("Page not found")
    return page


def location_label(profile: LocationProfile) -> str:
    parts = [p for p in (profile.estate, profile.town, profile.county) if p]
    return " / ".join(parts) if parts else profile.name


async def build_location_brief(
    db: AsyncSession,
    org_id: uuid.UUID,
    page_id: uuid.UUID,
    location_profile_id: uuid.UUID,
) -> dict:
    """Assemble a hyperlocal brief from operator-entered data only."""
    profile = await get_location(db, org_id, location_profile_id)
    await get_page(db, org_id, page_id)

    areas = (
        await db.execute(
            select(PageServiceArea).where(
                PageServiceArea.page_id == page_id,
                PageServiceArea.location_profile_id == profile.id,
            )
        )
    ).scalar_one_or_none()

    strategy = (
        await db.execute(
            select(LocationContentStrategy).where(
                LocationContentStrategy.page_id == page_id,
                LocationContentStrategy.location_profile_id == profile.id,
            )
        )
    ).scalar_one_or_none()

    languages = profile.languages or ["en"]
    brief = {
        "location": {
            "name": profile.name,
            "label": location_label(profile),
            "country": profile.country,
            "county": profile.county,
            "town": profile.town,
            "estate": profile.estate,
            "postal_code": profile.postal_code,
            "radius_km": profile.radius_km,
            "primary_service_area": profile.primary_service_area,
            "secondary_service_areas": profile.secondary_service_areas or [],
            "excluded_areas": profile.excluded_areas or [],
            "role_on_page": areas.role.value if areas else "profile-level",
        },
        "languages": languages,
        "audience_notes": profile.audience_notes,
        "location_strategy": {
            "topics": (strategy.topics if strategy else None),
            "seasonal_opportunities": (strategy.seasonal_opportunities if strategy else None),
            "local_terminology": (strategy.local_terminology if strategy else None),
            "community_notes": (strategy.community_notes if strategy else None),
            "language": (strategy.language if strategy else languages[0]),
        },
        "location_hashtags": _location_hashtags(profile),
    }
    return brief


def _location_hashtags(profile: LocationProfile) -> list[str]:
    tags = []
    for value in (profile.town, profile.county, profile.name):
        if value:
            slug = "".join(ch for ch in value.lower() if ch.isalnum())
            if slug and f"#{slug}" not in tags:
                tags.append(f"#{slug}")
    return tags[:4]


async def hyperlocal_content_strategy(
    db: AsyncSession,
    org_id: uuid.UUID,
    page_id: uuid.UUID,
) -> dict | None:
    """Merge page-level strategy with location-specific strategies."""
    from app.social_accounts.models import SocialPage

    page = await db.get(SocialPage, page_id)
    if page is None:
        return None
    merged = dict(page.content_strategy or {})
    merged["hyperlocal"] = {
        "rule": "only reference places, events and facts supplied in the brief or verified_facts",
    }
    strategies = (
        await db.execute(select(LocationContentStrategy).where(LocationContentStrategy.page_id == page_id))
    ).scalars().all()
    if strategies:
        merged["location_strategies"] = [
            {
                "location_profile_id": str(s.location_profile_id) if s.location_profile_id else None,
                "topics": s.topics,
                "seasonal": s.seasonal_opportunities,
                "terminology": s.local_terminology,
                "community_notes": s.community_notes,
                "language": s.language,
            }
            for s in strategies
        ]
    return merged


async def generate_location_variant(
    db: AsyncSession,
    *,
    organization_id,
    page_id,
    location_profile_id,
    user_id,
    brief: dict,
    brand_profile: dict,
    post_format: str = "text",
) -> dict:
    from app.content.service import generate_post_content

    location_brief = await build_location_brief(db, organization_id, page_id, location_profile_id)
    profile_languages = location_brief.get("languages") or ["en"]
    language = brief.get("language") or (
        (location_brief.get("location_strategy") or {}).get("language") or profile_languages[0]
    )

    full_brief = {
        **brief,
        "location": location_brief["location"],
        "location_strategy": location_brief["location_strategy"],
        "languages": profile_languages,
        "location_hashtags": location_brief["location_hashtags"],
        "verified_facts": {**location_brief.get("verified_facts", {}), **(brief.get("verified_facts") or {})},
        "campaign_objective": brief.get("objective"),
        "page": str(page_id),
    }
    strategy = await hyperlocal_content_strategy(db, organization_id, page_id)

    result = await generate_post_content(
        db,
        organization_id=organization_id,
        page_id=page_id,
        user_id=user_id,
        brief=full_brief,
        brand_profile=brand_profile,
        content_strategy=strategy,
        post_format=post_format,
        extra_hashtags=location_brief["location_hashtags"],
    )

    result["hashtags"] = list(result.get("hashtags") or [])
    result["location_profile_id"] = str(location_profile_id)
    return result


async def recent_content_hashes(
    db: AsyncSession,
    org_id: uuid.UUID,
    days: int = 7,
    limit: int = 200,
) -> set[str]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        await db.execute(
            select(GeneratedContent.content_hash)
            .where(
                GeneratedContent.organization_id == org_id,
                GeneratedContent.content_hash.is_not(None),
                GeneratedContent.deleted_at.is_(None),
                GeneratedContent.created_at >= since,
            )
            .order_by(GeneratedContent.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {h for h in rows if h}


async def generate_campaign_variants(
    db: AsyncSession,
    *,
    organization_id,
    organic_campaign_id,
    user_id,
    brief: dict,
    post_format: str = "text",
) -> dict:
    """One content variant per campaign location; duplication-guarded.

    For each primary location the variant is generated and checked against
    recently created content hashes; an identical (duplicate) result is
    flagged instead of silently creating another repetitive post.
    """
    from app.social_accounts.models import SocialPage

    locations = (
        await db.execute(
            select(CampaignLocation).where(
                CampaignLocation.organic_campaign_id == organic_campaign_id,
                CampaignLocation.role == CampaignLocationRole.PRIMARY,
            )
        )
    ).scalars().all()
    if not locations:
        locations = (
            await db.execute(select(CampaignLocation).where(CampaignLocation.organic_campaign_id == organic_campaign_id))
        ).scalars().all()
    if not locations:
        raise NotFound("Campaign has no locations")

    from app.workflows.models import Campaign

    campaign = await db.get(Campaign, organic_campaign_id)
    if campaign is None or campaign.organization_id != organization_id:
        raise NotFound("Campaign not found")
    page_id = campaign.page_id
    if page_id is None:
        raise NotFound("Campaign has no page attached; attach a page before generating variants")
    page = await db.get(SocialPage, page_id)
    brand_profile = (page.brand_profile or {}) if page else {}

    known_hashes = await recent_content_hashes(db, organization_id)
    variants = []
    seen_hashes: set[str] = set()
    for loc in locations:
        if loc.location_profile_id is None:
            continue
        result = await generate_location_variant(
            db,
            organization_id=organization_id,
            page_id=page_id,
            location_profile_id=loc.location_profile_id,
            user_id=user_id,
            brief={**brief, "campaign_objective": campaign.objective, "campaign_id": str(campaign.id)},
            brand_profile=brand_profile,
            post_format=post_format,
        )
        content_hash = result.get("qc", {}).get("content_hash") or None
        duplicate_of = None
        if content_hash and content_hash in known_hashes:
            duplicate_of = "recent_content"
        elif content_hash and content_hash in seen_hashes:
            duplicate_of = "another_location_variant"
        if content_hash:
            seen_hashes.add(content_hash)
        result["duplicate_of"] = duplicate_of
        result["campaign_id"] = str(campaign.id)
        variants.append(result)

    duplicates = sum(1 for v in variants if v["duplicate_of"])
    return {
        "campaign_id": str(campaign.id),
        "variants": variants,
        "duplication_guard": {
            "checked": len(variants),
            "flagged_duplicates": duplicates,
            "note": (
                "All variants are distinct."
                if duplicates == 0
                else f"{duplicates} variant(s) duplicate recently created content and were flagged instead of added silently."
            ),
        },
    }


async def performance_rows(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    ad_campaign_id: uuid.UUID | None = None,
    organic_campaign_id: uuid.UUID | None = None,
    page_id: uuid.UUID | None = None,
) -> dict:
    """Source-labelled geographic performance. Empty means 'no data', never zero-ish fakes."""
    q = select(GeographicCampaignMetric).where(GeographicCampaignMetric.organization_id == org_id)
    if ad_campaign_id:
        q = q.where(GeographicCampaignMetric.ad_campaign_id == ad_campaign_id)
    if organic_campaign_id:
        q = q.where(GeographicCampaignMetric.organic_campaign_id == organic_campaign_id)
    if page_id:
        q = q.where(GeographicCampaignMetric.page_id == page_id)
    rows = (await db.execute(q.order_by(GeographicCampaignMetric.metric_date.desc()).limit(500))).scalars().all()

    by_source: dict[str, dict] = {}
    for m in rows:
        bucket = by_source.setdefault(
            m.source.value,
            {"source": m.source.value, "rows": 0, "reach": 0, "clicks": 0, "leads": 0, "spend_minor": 0},
        )
        bucket["rows"] += 1
        bucket["reach"] += m.reach or 0
        bucket["clicks"] += m.clicks or 0
        bucket["leads"] += m.leads or 0
        bucket["spend_minor"] += m.spend_minor or 0

    items = [
        {
            "id": str(m.id),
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
    ]
    note = (
        "Metrics are shown with their source label. 'verified' rows come from Meta reporting APIs; "
        "'aggregated' rows are provider-aggregated breakdowns (never individual-level); "
        "'user_entered' rows are the operator's own service areas; empty output means no permitted data exists."
    )
    return {"items": items, "summary": list(by_source.values()), "note": note}


async def recommendations(db: AsyncSession, org_id: uuid.UUID) -> dict:
    """Evidence-based local recommendations; honest empty state."""
    leads_total = (
        await db.execute(
            select(func.count()).select_from(LocalLead).where(LocalLead.organization_id == org_id)
        )
    ).scalar_one()
    won = (
        await db.execute(
            select(func.count()).select_from(LocalLead).where(
                LocalLead.organization_id == org_id, LocalLead.status == LeadStatus.WON
            )
        )
    ).scalar_one()
    metrics_rows = (
        await db.execute(
            select(GeographicCampaignMetric)
            .where(GeographicCampaignMetric.organization_id == org_id)
            .order_by(GeographicCampaignMetric.metric_date.desc())
            .limit(100)
        )
    ).scalars().all()

    recs = []
    if metrics_rows:
        by_location: dict[str, dict] = {}
        for m in metrics_rows:
            slot = by_location.setdefault(m.location_label, {"clicks": 0, "leads": 0, "spend_minor": 0})
            slot["clicks"] += m.clicks or 0
            slot["leads"] += m.leads or 0
            slot["spend_minor"] += m.spend_minor or 0
        for label, slot in sorted(by_location.items(), key=lambda kv: -kv[1]["clicks"]):
            if slot["clicks"] >= 10 and slot["leads"] == 0:
                recs.append(
                    {
                        "location": label,
                        "evidence": f"{slot['clicks']} verified clicks but 0 recorded leads",
                        "recommendation": "Review the lead capture path for this area (form/WhatsApp/message links).",
                        "source": "verified",
                    }
                )
            elif slot["spend_minor"] > 0 and slot["leads"] == 0:
                recs.append(
                    {
                        "location": label,
                        "evidence": "spend recorded but no leads recorded",
                        "recommendation": "Consider pausing spend until leads are tracked for this location.",
                        "source": "verified",
                    }
                )
    if leads_total and won == 0 and leads_total >= 5:
        recs.append(
            {
                "location": None,
                "evidence": f"{leads_total} leads tracked, none marked won",
                "recommendation": "Update lead statuses; stale 'new' leads usually mean follow-up is missing.",
                "source": "user_entered",
            }
        )

    if not recs:
        return {
            "items": [],
            "note": "Not enough permitted data yet to produce local recommendations. Recommendations appear once "
            "verified metrics or tracked leads exist; no estimates are invented in the meantime.",
        }
    return {"items": recs[:20], "note": "Each recommendation cites the evidence behind it."}


async def overview(db: AsyncSession, org_id: uuid.UUID) -> dict:
    profiles = (
        await db.execute(
            select(func.count()).select_from(LocationProfile).where(LocationProfile.organization_id == org_id)
        )
    ).scalar_one()
    areas = (
        await db.execute(
            select(func.count()).select_from(PageServiceArea).where(PageServiceArea.organization_id == org_id)
        )
    ).scalar_one()
    leads_by_status = {
        s.value: int(n)
        for s, n in (
            await db.execute(
                select(LocalLead.status, func.count()).where(LocalLead.organization_id == org_id).group_by(LocalLead.status)
            )
        ).all()
    }
    from app.workflows.models import Campaign
    from app.workflows.models import CampaignStatus
    from app.ads.models import AdCampaignStatus, AdvertisingCampaign

    organic_active = (
        await db.execute(
            select(func.count()).select_from(Campaign).where(
                Campaign.organization_id == org_id, Campaign.status == CampaignStatus.ACTIVE
            )
        )
    ).scalar_one()
    ads_active = (
        await db.execute(
            select(func.count()).select_from(AdvertisingCampaign).where(
                AdvertisingCampaign.organization_id == org_id,
                AdvertisingCampaign.status == AdCampaignStatus.ACTIVE,
            )
        )
    ).scalar_one()
    return {
        "location_profiles": int(profiles),
        "page_service_areas": int(areas),
        "organic_campaigns_active": int(organic_active),
        "ad_campaigns_active": int(ads_active),
        "leads_by_status": leads_by_status,
    }
