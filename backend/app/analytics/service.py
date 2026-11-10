"""Analytics service: verified Graph insights pull + evidence-based growth.

Everything here is evidence-based: recommendations are generated ONLY over
stored snapshots and real page fields, and every claim carries the numbers
that justify it. No fabricated "growing X%" claims.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.analytics.models import GrowthRecommendation, MetricBundle, MetricSnapshot
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.integrations.meta.client import GraphClient
from app.social_accounts.models import OAuthToken, OAuthTokenPurpose
from app.worker import celery_app

log = get_logger(__name__)

BUNDLES = {
    "engagement": [
        "page_actions_post_reactions_total",
        "page_actions_post_comments",
        "page_post_engagements",
    ],
    "visibility": [
        "page_content_activity",
        "page_profile_views",
        "page_views_total",
    ],
    "audience_builder": [
        "page_consumptions_by_consumption_type",
    ],
}

METRIC_TO_BUNDLE = {m: b for b, metrics in BUNDLES.items() for m in metrics}


async def fetch_page_insights(db, page, since: datetime, until: datetime) -> dict:
    """Pull verified insight metrics for a page and upsert snapshots."""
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
        raise PermissionError("no page token available; reconnect the page")
    token = decrypt_secret(token_row.encrypted_token)

    stored = 0
    stored_skipped = 0
    accepted = 0
    async with GraphClient(token, timeout=40.0) as client:
        for bundle, metric_names in BUNDLES.items():
            try:
                rows = await client.page_insights(
                    page.external_page_id,
                    metric_names,
                    since=str(int(since.timestamp())),
                    until=str(int(until.timestamp())),
                )
            except Exception as exc:
                log.info("insights pull skipped for bundle %s: %s", bundle, exc)
                continue
            for data_row in rows or []:
                values = data_row.get("values") or []
                metric = (data_row.get("name") or "").strip()

                for v in values:
                    start = v.get("start_time") or v.get("end_time")
                    end = v.get("end_time") or start
                    if not start or not end:
                        continue
                    start_dt = _parse_dt(start)
                    end_dt = _parse_dt(end)

                    res = await db.execute(
                        select(MetricSnapshot).where(
                            MetricSnapshot.organization_id == page.organization_id,
                            MetricSnapshot.page_id == page.id,
                            MetricSnapshot.metric == metric,
                            MetricSnapshot.period_start == start_dt,
                            MetricSnapshot.period_end == end_dt,
                        )
                    )
                    snapshot = res.scalar_one_or_none()
                    value = float(v.get("value") or 0)
                    if snapshot is None:
                        snapshot = MetricSnapshot(
                            organization_id=page.organization_id,
                            page_id=page.id,
                            metric=metric,
                            bundle=MetricBundle(bundle),
                            value=value,
                            period_start=start_dt,
                            period_end=end_dt,
                            source="insights",
                        )
                        db.add(snapshot)
                        stored += 1
                    else:
                        snapshot.value = value
                        stored_skipped += 1
                    accepted += 1
    return {"stored": stored, "updated": stored_skipped, "points": accepted}


def _parse_dt(value) -> datetime:
    from datetime import datetime as dt

    if isinstance(value, dt):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    return dt.fromisoformat(str(value).replace("Z", "+00:00"))


def summary(snapshots: list[MetricSnapshot]) -> dict:
    """Deterministic summary across snapshots (always valid, honest deltas)."""
    grouped: dict[str, list[tuple[datetime, float]]] = {}
    for s in snapshots:
        grouped.setdefault(s.metric, []).append((s.period_end, float(s.value)))
    series = {}
    for metric, points in grouped.items():
        points.sort()
        series[metric] = [
            {"period_end": p.isoformat(), "value": v}
            for p, v in points
        ]
        first, last = points[0][1], points[-1][1]
        series[metric + "_delta"] = round(last - first, 4)
    latest = {}
    for metric, points in grouped.items():
        points.sort()
        latest[metric] = points[-1][1]
    return {"series": series, "latest": latest, "snapshot_count": len(snapshots)}
