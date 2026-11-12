"""Advertising safety logic: launch gate, spending limits, insights sync.

Nothing here launches or spends money on its own. `launch_campaign`
refuses unless (a) the campaign is approved, (b) the operator explicitly
confirmed the budget, (c) org-wide spending limits allow it, and (d) a
Meta Ads client (i.e. actual Meta authorization) is available.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.ads.meta_client import MetaAdsClient, MetaAdsError, get_ads_client
from app.ads.models import (
    AdCampaignStatus,
    AdObjective,
    AdvertisingAccount,
    AdvertisingAdSet,
    AdvertisingApprovalRecord,
    AdvertisingBudgetLimit,
    AdvertisingCampaign,
    AdvertisingCreative,
    BudgetScope,
    BudgetMode,
)
from app.core.logging import get_logger
from app.hyperlocal.models import GeographicCampaignMetric, MetricSource

log = get_logger(__name__)

OBJECTIVE_TO_META = {
    AdObjective.OUTCOME_AWARENESS: "OUTCOME_AWARENESS",
    AdObjective.OUTCOME_TRAFFIC: "OUTCOME_TRAFFIC",
    AdObjective.OUTCOME_ENGAGEMENT: "OUTCOME_ENGAGEMENT",
    AdObjective.OUTCOME_LEADS: "OUTCOME_LEADS",
}


class LaunchBlocked(Exception):
    """Launch refused; carries an honest, user-facing reason."""


async def get_account(db: AsyncSession, org_id: uuid.UUID, account_id: uuid.UUID) -> AdvertisingAccount:
    account = await db.get(AdvertisingAccount, account_id)
    if account is None or account.organization_id != org_id or account.disconnected_at is not None:
        raise LookupError("Advertising account not found")
    return account


async def get_campaign(db: AsyncSession, org_id: uuid.UUID, campaign_id: uuid.UUID) -> AdvertisingCampaign:
    campaign = await db.get(AdvertisingCampaign, campaign_id)
    if campaign is None or campaign.organization_id != org_id:
        raise LookupError("Advertising campaign not found")
    return campaign


async def check_spending_limits(
    db: AsyncSession,
    org_id: uuid.UUID,
    campaign: AdvertisingCampaign,
    account: AdvertisingAccount,
) -> None:
    """Raise LaunchBlocked when account/campaign limits would be exceeded.

    Account scope: compares this month's already-launched spend for the
    account (sum of campaign budgets of active campaigns) against the
    account-level monthly limit. Campaign scope: campaign budget against
    its own daily/monthly limit. Strictly a pre-launch guard; real spend
    still comes from Meta reporting only.
    """
    limits = (
        await db.execute(
            select(AdvertisingBudgetLimit).where(
                AdvertisingBudgetLimit.organization_id == org_id,
                AdvertisingBudgetLimit.ad_account_id == account.id,
            )
        )
    ).scalars().all()
    account_monthly = next(
        (lim.monthly_limit_minor for lim in limits if lim.scope == BudgetScope.ACCOUNT and lim.monthly_limit_minor),
        None,
    )
    if account_monthly is not None:
        total_budgets = (
            await db.execute(
                select(func.coalesce(func.sum(AdvertisingCampaign.budget_minor), 0)).where(
                    AdvertisingCampaign.organization_id == org_id,
                    AdvertisingCampaign.account_id == account.id,
                    AdvertisingCampaign.status.in_(
                        [AdCampaignStatus.ACTIVE, AdCampaignStatus.PENDING_APPROVAL, AdCampaignStatus.APPROVED]
                    ),
                    AdvertisingCampaign.id != campaign.id,
                )
            )
        ).scalar_one()
        if int(total_budgets) + int(campaign.budget_minor) > int(account_monthly):
            raise LaunchBlocked(
                "Launch blocked: account monthly spending limit reached. "
                f"Committed {int(total_budgets) + int(campaign.budget_minor)} minor units exceeds the "
                f"{int(account_monthly)} limit. Raise the limit or pause other campaigns."
            )

    campaign_limits = (
        await db.execute(
            select(AdvertisingBudgetLimit).where(
                AdvertisingBudgetLimit.organization_id == org_id,
                AdvertisingBudgetLimit.scope == BudgetScope.CAMPAIGN,
                AdvertisingBudgetLimit.ad_campaign_id == campaign.id,
            )
        )
    ).scalars().all()
    for lim in campaign_limits:
        if lim.daily_limit_minor and campaign.budget_mode == BudgetMode.DAILY and campaign.budget_minor > lim.daily_limit_minor:
            raise LaunchBlocked(
                "Launch blocked: campaign budget exceeds the campaign-level daily spending limit "
                f"({campaign.budget_minor} > {lim.daily_limit_minor} minor units)."
            )
        if lim.monthly_limit_minor and campaign.budget_minor > lim.monthly_limit_minor:
            raise LaunchBlocked(
                "Launch blocked: campaign budget exceeds the campaign-level monthly spending limit."
            )


def _geo_locations_payload(campaign: AdvertisingCampaign) -> list[dict]:
    """Translate stored location snapshots into Meta geo_locations format.

    Meta requires either location keys (country + regions/cities) or
    custom_locations with radius; we send what the operator configured.
    """
    locations = campaign.locations_snapshot or []
    custom = []
    for loc in locations:
        entry: dict = {
            "name": loc.get("label") or "area",
            "radius": int(loc.get("radius_km") or 10),
            "distance_unit": "kilometer",
        }
        if loc.get("latitude") is not None:
            entry["latitude"] = loc["latitude"]
        if loc.get("longitude") is not None:
            entry["longitude"] = loc["longitude"]
        custom.append(entry)
    geo: dict = {}
    if custom:
        geo["custom_locations"] = custom
        geo["location_types"] = ["home", "recent"]
    return [geo] if geo else []


def _campaign_payload(campaign: AdvertisingCampaign) -> dict:
    payload: dict = {
        "name": campaign.name,
        "objective": OBJECTIVE_TO_META[campaign.objective],
        "status": "PAUSED",  # created paused; the operator activates explicitly
        "special_ad_categories": [campaign.special_ad_category] if campaign.special_ad_category else [],
    }
    if campaign.special_ad_category:
        payload["special_ad_category"] = campaign.special_ad_category
    return payload


async def launch_campaign(
    db: AsyncSession,
    org_id: uuid.UUID,
    campaign_id: uuid.UUID,
    user_id,
) -> AdvertisingCampaign:
    campaign = await get_campaign(db, org_id, campaign_id)
    account = await get_account(db, org_id, campaign.account_id)

    if campaign.status == AdCampaignStatus.ACTIVE:
        raise LaunchBlocked("Campaign is already active.")
    if campaign.status != AdCampaignStatus.APPROVED:
        raise LaunchBlocked(
            "Launch blocked: campaign has not completed human approval "
            "(submit for approval, confirm the budget, then approve)."
        )
    if not campaign.budget_confirmed:
        raise LaunchBlocked("Launch blocked: budget was never explicitly confirmed.")

    latest_approval = (
        await db.execute(
            select(AdvertisingApprovalRecord)
            .where(
                AdvertisingApprovalRecord.campaign_id == campaign.id,
                AdvertisingApprovalRecord.decision.is_not(None),
            )
            .order_by(AdvertisingApprovalRecord.requested_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest_approval is None or latest_approval.decision.value != "approved":
        raise LaunchBlocked("Launch blocked: no approved approval record exists for this campaign.")

    await check_spending_limits(db, org_id, campaign, account)

    client = get_ads_client()
    if client is None:
        raise LaunchBlocked(
            "Launch unavailable: Meta Ads is not configured/authorized on this platform, so no money can be "
            "spent. Configure META_APP_ID/META_APP_SECRET/META_ADS_ACCESS_TOKEN. Organic publishing remains "
            "fully available."
        )

    try:
        created = await client.create_campaign(account.external_account_id, _campaign_payload(campaign))
        campaign.meta_campaign_id = str(created.get("id") or "")
        for adset in (
            await db.execute(
                select(AdvertisingAdSet).where(AdvertisingAdSet.campaign_id == campaign.id)
            )
        ).scalars().all():
            adset_payload: dict = {
                "name": adset.name,
                "targeting": adset.targeting or {"geo_locations": _geo_locations_payload(campaign)},
            }
            if adset.daily_budget_minor:
                adset_payload["daily_budget"] = adset.daily_budget_minor
            if adset.lifetime_budget_minor:
                adset_payload["lifetime_budget"] = adset.lifetime_budget_minor
            created_adset = await client.create_adset(campaign.meta_campaign_id, adset_payload)
            adset.meta_adset_id = str(created_adset.get("id") or "")
        for creative in (
            await db.execute(
                select(AdvertisingCreative).where(AdvertisingCreative.campaign_id == campaign.id)
            )
        ).scalars().all():
            creative_payload = {
                "name": creative.headline or campaign.name,
                "body": creative.body,
            }
            created_creative = await client.create_creative(campaign.meta_campaign_id, creative_payload)
            creative.meta_creative_id = str(created_creative.get("id") or "")
    except MetaAdsError as exc:
        campaign.status = AdCampaignStatus.ERROR
        campaign.launch_error = str(exc)[:1000]
        await db.flush()
        raise LaunchBlocked(f"Meta rejected the launch: {exc}") from exc

    campaign.status = AdCampaignStatus.ACTIVE
    campaign.launched_at = datetime.now(timezone.utc)
    campaign.launch_error = None
    await db.flush()
    return campaign


async def set_meta_status(
    campaign: AdvertisingCampaign,
    client: MetaAdsClient | None,
    status: str,
) -> None:
    """Push a status change to Meta when the campaign was actually launched."""
    if campaign.meta_campaign_id and client is not None:
        await client.update_campaign_status(campaign.meta_campaign_id, status)


async def sync_insights(
    db: AsyncSession,
    org_id: uuid.UUID,
    campaign_id: uuid.UUID,
) -> tuple[list[GeographicCampaignMetric], str]:
    """Fetch campaign insights from Meta when authorized; otherwise report
    honestly. Returns (metrics, note). Never fabricates numbers."""
    campaign = await get_campaign(db, org_id, campaign_id)
    client = get_ads_client()
    if campaign.meta_campaign_id is None or client is None:
        stored = (
            await db.execute(
                select(GeographicCampaignMetric).where(
                    GeographicCampaignMetric.ad_campaign_id == campaign.id
                )
            )
        ).scalars().all()
        note = (
            "No Meta authorization on this platform: insights cannot be fetched, so no numbers are shown. "
            "Organic publishing and locally stored metrics remain available."
        )
        return list(stored), note

    try:
        data = await client.fetch_insights(campaign.meta_campaign_id, {"date_preset": "maximum"})
    except MetaAdsError as exc:
        stored = (
            await db.execute(
                select(GeographicCampaignMetric).where(
                    GeographicCampaignMetric.ad_campaign_id == campaign.id
                )
            )
        ).scalars().all()
        return list(stored), f"Meta insights unavailable right now: {str(exc)[:200]}"

    rows = data.get("data", [])
    saved: list[GeographicCampaignMetric] = []
    today = date.today()
    for row in rows:
        location_label = "all locations"
        for breakdown in row.get("breakdowns", []) or []:
            vals = breakdown.get("values", []) or []
            if vals:
                location_label = str(vals[0].get("value") or location_label)
        metric = GeographicCampaignMetric(
            organization_id=org_id,
            ad_campaign_id=campaign.id,
            dedup_key=f"ad:{campaign.id}:{row.get('date_start', '')}:{location_label}",
            location_label=location_label,
            metric_date=today,
            source=MetricSource.VERIFIED,
            reach=_int_or_none(row.get("reach")),
            impressions=_int_or_none(row.get("impressions")),
            engagement=_int_or_none(row.get("inline_post_engagement")),
            clicks=_int_or_none(row.get("clicks")),
            spend_minor=_int_or_none(row.get("spend")),
            currency=row.get("account_currency") or campaign.currency,
            fetched_at=datetime.now(timezone.utc),
        )
        db.add(metric)
        saved.append(metric)
    await db.flush()
    return saved, "Verified metrics fetched from Meta reporting APIs."


def _int_or_none(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
