"""Analytics models: metric snapshots + growth recommendations.

Deprecated Graph metrics (page_fans, page_impressions and friends) are
never surfaced; the metric catalogue moves with verified Graph versions.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MetricBundle(StrEnum):
    ENGAGEMENT = "engagement"
    VISIBILITY = "visibility"
    AUDIENCE_BUILDER = "audience_builder"


class MetricSnapshot(Base):
    """One metric value for a page over a period, ingested from Graph insights."""

    __tablename__ = "metric_snapshots"
    __table_args__ = (
        UniqueConstraint("organization_id", "page_id", "metric", "period_start", "period_end", name="uq_metric_row"),
        Index("ix_metric_org_page", "organization_id", "page_id", "period_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=False
    )
    metric: Mapped[str] = mapped_column(String(80), nullable=False)  # Graph metric name
    bundle: Mapped[MetricBundle] = mapped_column(
        Enum(MetricBundle, native_enum=False, length=24), nullable=False
    )
    value: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)  # insights|webhook|manual
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GrowthRecommendation(Base):
    """AI growth insight strictly backed by stored snapshots + real fields."""

    __tablename__ = "growth_recommendations"
    __table_args__ = (Index("ix_growth_org_page", "organization_id", "page_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        Enum("new", "accepted", "dismissed", native_enum=False, length=16), default="new", nullable=False
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=True)  # posting_time | reply_gaps | ...
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    action: Mapped[str | None] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
