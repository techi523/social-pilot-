"""Hyperlocal targeting models: location profiles, page service areas,
campaign locations, per-location content strategies, geographic metrics,
local leads and conversion events.

Every table is organization-scoped. Money values are minor units (cents).
Metric rows carry a `source` label so reporting can distinguish verified
Meta data from aggregated estimates and user-entered service areas;
nothing in this module ever fabricates geographic numbers.
"""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AreaRole(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    EXCLUDED = "excluded"


class CampaignLocationRole(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"


class MetricSource(StrEnum):
    VERIFIED = "verified"            # straight from Meta reporting APIs
    AGGREGATED = "aggregated"        # Meta-aggregated breakdowns (no individuals)
    ESTIMATE = "estimate"            # provider-supplied estimate, labelled as such
    USER_ENTERED = "user_entered"    # typed in by the operator (their own areas)
    UNAVAILABLE = "unavailable"      # explicitly reported as not provided by Meta


class LeadSource(StrEnum):
    ORGANIC = "organic"
    PAID = "paid"
    MANUAL = "manual"
    MESSAGE = "message"
    FORM = "form"


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    WON = "won"
    LOST = "lost"


class ConversionEventType(StrEnum):
    LEAD = "lead"
    WEBSITE_VISIT = "website_visit"
    MESSAGE = "message"
    PURCHASE = "purchase"


class LocationProfile(Base):
    """A geographical targeting profile for one organization."""

    __tablename__ = "location_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_location_profile_org_name"),
        Index("ix_location_profiles_org", "organization_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    country: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    county: Mapped[str | None] = mapped_column(String(120), nullable=True)
    town: Mapped[str | None] = mapped_column(String(120), nullable=True)
    estate: Mapped[str | None] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    radius_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    primary_service_area: Mapped[str | None] = mapped_column(String(200), nullable=True)
    secondary_service_areas: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    excluded_areas: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    languages: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    audience_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class PageServiceArea(Base):
    """One area target on one page: primary / secondary / excluded."""

    __tablename__ = "page_service_areas"
    __table_args__ = (
        UniqueConstraint("page_id", "location_profile_id", name="uq_page_area_profile"),
        Index("ix_page_service_areas_page", "page_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=False
    )
    location_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("location_profiles.id", ondelete="SET NULL"), nullable=True
    )
    area_label: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[AreaRole] = mapped_column(Enum(AreaRole, native_enum=False, length=20), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LocationContentStrategy(Base):
    """Per (page, location) content strategy: topics, seasonality, terminology."""

    __tablename__ = "location_content_strategies"
    __table_args__ = (
        UniqueConstraint("page_id", "location_profile_id", name="uq_location_strategy_page_profile"),
        Index("ix_location_strategies_page", "page_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=False
    )
    location_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("location_profiles.id", ondelete="CASCADE"), nullable=True
    )
    topics: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    seasonal_opportunities: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    local_terminology: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    community_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class CampaignLocation(Base):
    """Links a campaign (organic or paid) to a location profile."""

    __tablename__ = "campaign_locations"
    __table_args__ = (
        UniqueConstraint(
            "location_profile_id", "organic_campaign_id", "ad_campaign_id", name="uq_campaign_location"
        ),
        Index("ix_campaign_locations_org", "organization_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    organic_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=True
    )
    ad_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=True
    )
    location_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("location_profiles.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[CampaignLocationRole] = mapped_column(
        Enum(CampaignLocationRole, native_enum=False, length=20), nullable=False
    )
    radius_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class GeographicCampaignMetric(Base):
    """One geographic performance row. Source-labelled; never synthesized."""

    __tablename__ = "geographic_campaign_metrics"
    __table_args__ = (
        UniqueConstraint("organization_id", "dedup_key", "metric_date", name="uq_geo_metric_row"),
        Index("ix_geo_metrics_campaign", "organization_id", "ad_campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    ad_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=True
    )
    organic_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="SET NULL"), nullable=True
    )
    dedup_key: Mapped[str] = mapped_column(String(120), nullable=False)
    location_label: Mapped[str] = mapped_column(String(200), nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[MetricSource] = mapped_column(Enum(MetricSource, native_enum=False, length=20), nullable=False)
    reach: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impressions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engagement: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clicks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    leads: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spend_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    cost_per_result_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LocalLead(Base):
    __tablename__ = "local_leads"
    __table_args__ = (
        Index("ix_local_leads_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="SET NULL"), nullable=True
    )
    ad_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="SET NULL"), nullable=True
    )
    organic_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    email: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source: Mapped[LeadSource] = mapped_column(Enum(LeadSource, native_enum=False, length=20), nullable=False)
    location_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus, native_enum=False, length=20), default=LeadStatus.NEW, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class CampaignConversionEvent(Base):
    __tablename__ = "campaign_conversion_events"
    __table_args__ = (
        Index("ix_conversion_events_campaign", "organization_id", "ad_campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    ad_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=True
    )
    organic_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=True
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("local_leads.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[ConversionEventType] = mapped_column(
        Enum(ConversionEventType, native_enum=False, length=24), nullable=False
    )
    source: Mapped[MetricSource] = mapped_column(Enum(MetricSource, native_enum=False, length=20), nullable=False)
    location_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    value_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
