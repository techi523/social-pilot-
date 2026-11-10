"""Analytics endpoints: /api/v1/analytics"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import service as analytics_service
from app.analytics.growth import generate_growth_recommendations
from app.analytics.models import GrowthRecommendation, MetricSnapshot
from app.auth.dependencies import OrgContext, get_org_context, require_permission
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.social_accounts.models import SocialPage

router = APIRouter(prefix="/analytics", tags=["analytics"])


async def _load_page(db, page_id: uuid.UUID, org_id: uuid.UUID) -> SocialPage:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Page not found")
    return page


class FetchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: int = Field(default=28, ge=1, le=90)


@router.post("/pages/{page_id}/fetch")
async def fetch_insights(
    page_id: uuid.UUID,
    body: FetchBody | None = None,
    ctx: OrgContext = Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await _load_page(db, page_id, ctx.organization.id)
    until = datetime.now(UTC)
    since = until - timedelta(days=(body.days if body else 28))
    try:
        result = await analytics_service.fetch_page_insights(db, page, since, until)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    await record_audit(
        db, "analytics.insights_fetched", "metric_snapshot", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(page.id), context=result,
    )
    return {"page_id": str(page.id), **result}


@router.get("/pages/{page_id}/metrics")
async def get_metrics(
    page_id: uuid.UUID,
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
    days: int = Query(default=28, ge=1, le=180),
) -> dict:
    page = await _load_page(db, page_id, ctx.organization.id)
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (
        (
            await db.execute(
                select(MetricSnapshot)
                .where(
                    MetricSnapshot.organization_id == ctx.organization.id,
                    MetricSnapshot.page_id == page.id,
                    MetricSnapshot.period_end >= since,
                )
                .order_by(MetricSnapshot.period_end.asc())
            )
        )
        .scalars()
        .all()
    )
    return {"page_id": str(page.id), **analytics_service.summary(rows)}


@router.post("/pages/{page_id}/recommendations")
async def create_recommendations(
    page_id: uuid.UUID,
    ctx: OrgContext = Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await _load_page(db, page_id, ctx.organization.id)
    recs = await generate_growth_recommendations(
        db, page_id=page.id, org_id=ctx.organization.id
    )
    snapshot_count = await db.scalar(
        select(func.count(MetricSnapshot.id)).where(
            MetricSnapshot.organization_id == ctx.organization.id,
            MetricSnapshot.page_id == page.id,
        )
    )
    return {
        "page_id": str(page.id),
        "created": len(recs),
        "snapshot_count": int(snapshot_count or 0),
        "items": [
            {
                "id": str(r.id),
                "kind": r.kind,
                "title": r.title,
                "evidence": r.evidence,
                "action": r.action,
                "status": r.status,
            }
            for r in recs
        ],
    }


@router.get("/pages/{page_id}/recommendations")
async def list_recommendations(
    page_id: uuid.UUID,
    ctx: OrgContext = Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
    rec_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, le=100),
) -> dict:
    page = await _load_page(db, page_id, ctx.organization.id)
    q = select(GrowthRecommendation).where(
        GrowthRecommendation.organization_id == ctx.organization.id,
        GrowthRecommendation.page_id == page.id,
    )
    if rec_status:
        if rec_status not in ("new", "accepted", "dismissed"):
            raise HTTPException(status_code=422, detail="status must be new, accepted or dismissed")
        q = q.where(GrowthRecommendation.status == rec_status)
    rows = (await db.execute(q.order_by(GrowthRecommendation.created_at.desc()).limit(limit))).scalars().all()
    return {
        "page_id": str(page.id),
        "items": [
            {
                "id": str(r.id),
                "kind": r.kind,
                "title": r.title,
                "evidence": r.evidence,
                "action": r.action,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


class RecommendationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(...)


@router.patch("/recommendations/{rec_id}")
async def update_recommendation(
    rec_id: uuid.UUID,
    body: RecommendationPatch,
    ctx: OrgContext = Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rec = await db.get(GrowthRecommendation, rec_id)
    if rec is None or rec.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    if body.status not in ("new", "accepted", "dismissed"):
        raise HTTPException(status_code=422, detail="status must be new, accepted or dismissed")
    rec.status = body.status
    await db.flush()
    await record_audit(
        db, "analytics.recommendation_updated", "growth_recommendation",
        organization_id=ctx.organization.id, actor_user_id=ctx.user.id,
        resource_id=str(rec.id), context={"status": body.status},
    )
    return {
        "id": str(rec.id),
        "status": rec.status,
        "title": rec.title,
        "evidence": rec.evidence,
        "action": rec.action,
    }
