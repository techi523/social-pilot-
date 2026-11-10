"""Growth engine: deterministic recommendations over stored evidence.

Rules are computed only from real snapshots and real page state; the AI
narrative layer is optional and cannot override the evidence or actions.
"""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.models import GrowthRecommendation, MetricBundle, MetricSnapshot
from app.ai.registry import ai_status


def candidate_recommendations(snapshots: list[MetricSnapshot]) -> list[dict]:
    """Rule-based candidate recommendations with explicit evidence."""
    grouped: dict[str, list[tuple]] = {}
    for s in snapshots:
        grouped.setdefault(s.metric, []).append((s.period_end, s.period_start, float(s.value)))

    out = []
    for metric, points in grouped.items():
        points.sort()
        full_span = (points[-1][0] - points[0][0]).days
        if full_span >= 7:
            mid = full_span // 2
            first_half = [v for end, start, v in points if (end - points[0][0]).days <= mid]
            second_half = [v for end, start, v in points if (end - points[0][0]).days > mid]
            if first_half and second_half:
                f_avg = sum(first_half) / len(first_half)
                s_avg = sum(second_half) / len(second_half)
                if s_avg < f_avg * 0.7:
                    out.append(
                        {
                            "kind": "metric_drop",
                            "metric": metric,
                            "title": f"{metric.replace('_', ' ').title()} is trending down",
                            "evidence": {
                                "recent_average": round(s_avg, 2),
                                "previous_average": round(f_avg, 2),
                                "window_days": full_span,
                            },
                            "action": (
                                f"Review what changed around {points[0][0].date().isoformat()}: check"
                                " posting cadence over the period, whether replies dropped, or whether"
                                " content topics drifted from what performed earlier."
                            ),
                        }
                    )
                elif s_avg >= f_avg * 1.3:
                    out.append(
                        {
                            "kind": "metric_gain",
                            "metric": metric,
                            "title": f"{metric.replace('_', ' ').title()} is trending up - double down",
                            "evidence": {
                                "recent_average": round(s_avg, 2),
                                "previous_average": round(f_avg, 2),
                                "window_days": full_span,
                            },
                            "action": (
                                f"Schedule more content in the style/time window that drove this; keep"
                                " monitoring {metric} for a plateau before scaling further."
                            ),
                        }
                    )
    return out


def engagement_rate_hypothesis(snapshots: list[MetricSnapshot]) -> dict | None:
    """Compare engagement vs visibility bundles to recommend reply/copy changes."""
    eng = [s for s in snapshots if s.bundle == MetricBundle.ENGAGEMENT]
    vis = [s for s in snapshots if s.bundle == MetricBundle.VISIBILITY]
    if eng and vis:
        eng_avg = sum(float(e.value) for e in eng) / len(eng)
        vis_avg = sum(float(v.value) for v in vis) / len(vis)
        if vis_avg and eng_avg / vis_avg < 0.05:
            return {
                "kind": "reply_gaps",
                "metric": "engagement_vs_visibility",
                "title": "Content is being seen but not engaged",
                "evidence": {
                    "engagement_bundle_average": round(eng_avg, 2),
                    "visibility_bundle_average": round(vis_avg, 2),
                    "ratio": round(eng_avg / vis_avg, 4),
                },
                "action": (
                    "Add explicit questions or CTAs to posts, and ensure no inbox conversations"
                    " are left unanswered (reply drafts turn around in <24 hours)."
                ),
            }
    return None


async def generate_growth_recommendations(db: AsyncSession, *, page_id: uuid.UUID, org_id: uuid.UUID) -> list[GrowthRecommendation]:
    """Create recommendation rows for a page (dedupe against recent ones)."""
    snaps = (
        (
            await db.execute(
                select(MetricSnapshot)
                .where(MetricSnapshot.organization_id == org_id, MetricSnapshot.page_id == page_id)
                .order_by(MetricSnapshot.period_end.asc())
                .limit(2000)
            )
        )
        .scalars()
        .all()
    )
    candidates = candidate_recommendations(snaps) + [x for x in [engagement_rate_hypothesis(snaps)] if x]

    recent = (
        (
            await db.execute(
                select(GrowthRecommendation.title, GrowthRecommendation.status).where(
                    GrowthRecommendation.organization_id == org_id,
                    GrowthRecommendation.page_id == page_id,
                    GrowthRecommendation.status.in_(["new", "accepted"]),
                )
            )
        ).all()
    )
    recent_titles = {r.title for r in recent}

    results = []
    for cand in candidates:
        if cand["title"] in recent_titles:
            continue
        rec = GrowthRecommendation(
            organization_id=org_id,
            page_id=page_id,
            kind=cand.get("kind"),
            title=cand["title"],
            evidence=cand.get("evidence"),
            action=cand.get("action"),
        )
        db.add(rec)
        results.append(rec)
    await db.flush()
    return results
