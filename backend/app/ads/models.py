"""Meta Ads integration models: connected ad accounts, campaign drafts,
ad sets, creatives, spending limits, approval records.

SAFETY INVARIANTS (enforced in app/ads/service.py):
- No campaign ever launches without: budget_confirmed=True AND an approved
  AdvertisingApprovalRecord AND status transition draft->pending->approved.
- Account-level and campaign-level spending limits block launch.
- Meta advertising policies / special-ad-category rules are never bypassed:
  the client relays what the operator provides and Meta remains the
  authority; unavailable capabilities degrade to organic publishing.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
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


class AdAccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    REVOKED = "revoked"


class AdCampaignStatus(StrEnum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"
    REJECTED = "rejected"
    COMPLETED = "completed"
    ERROR = "error"


class AdObjective(StrEnum):
    OUTCOME_AWARENESS = "outcome_awareness"
    OUTCOME_TRAFFIC = "outcome_traffic"
    OUTCOME_ENGAGEMENT = "outcome_engagement"
    OUTCOME_LEADS = "outcome_leads"


class BudgetMode(StrEnum):
    DAILY = "daily"
    LIFETIME = "lifetime"


class BudgetScope(StrEnum):
    ACCOUNT = "account"
    CAMPAIGN = "campaign"


class ApprovalDecision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class AdvertisingAccount(Base):
    __tablename__ = "advertising_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_account_id", name="uq_adaccount_org_external"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connected_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    external_account_id: Mapped[str] = mapped_column(String(100), nullable=False)  # act_<id>
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    status: Mapped[AdAccountStatus] = mapped_column(
        Enum(AdAccountStatus, native_enum=False, length=20), default=AdAccountStatus.ACTIVE, nullable=False
    )
    meta_permissions: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AdvertisingCampaign(Base):
    __tablename__ = "advertising_campaigns"
    __table_args__ = (
        Index("ix_ad_campaigns_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_accounts.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[AdObjective] = mapped_column(
        Enum(AdObjective, native_enum=False, length=40), nullable=False
    )
    special_ad_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[AdCampaignStatus] = mapped_column(
        Enum(AdCampaignStatus, native_enum=False, length=24), default=AdCampaignStatus.DRAFT, nullable=False
    )
    budget_mode: Mapped[BudgetMode] = mapped_column(
        Enum(BudgetMode, native_enum=False, length=20), default=BudgetMode.DAILY, nullable=False
    )
    budget_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locations_snapshot: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    budget_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    spent_minor: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    meta_campaign_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    launched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    launch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class AdvertisingAdSet(Base):
    __tablename__ = "advertising_ad_sets"
    __table_args__ = (
        Index("ix_ad_sets_campaign", "campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    daily_budget_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lifetime_budget_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    optimization_goal: Mapped[str | None] = mapped_column(String(80), nullable=True)
    targeting: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    meta_adset_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AdvertisingCreative(Base):
    __tablename__ = "advertising_creatives"
    __table_args__ = (
        Index("ix_ad_creatives_campaign", "campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    content_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("generated_content.id", ondelete="SET NULL"), nullable=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="SET NULL"), nullable=True
    )
    format: Mapped[str] = mapped_column(String(40), default="text", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    headline: Mapped[str | None] = mapped_column(String(200), nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    media_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    meta_creative_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AdvertisingBudgetLimit(Base):
    """Account-level or campaign-level spending guardrail (minor units)."""

    __tablename__ = "advertising_budget_limits"
    __table_args__ = (
        Index("ix_ad_budget_limits_org", "organization_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    scope: Mapped[BudgetScope] = mapped_column(Enum(BudgetScope, native_enum=False, length=20), nullable=False)
    ad_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_accounts.id", ondelete="CASCADE"), nullable=True
    )
    ad_campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=True
    )
    daily_limit_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_limit_minor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AdvertisingApprovalRecord(Base):
    __tablename__ = "advertising_approval_records"
    __table_args__ = (
        Index("ix_ad_approvals_campaign", "campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("advertising_campaigns.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decision: Mapped[ApprovalDecision | None] = mapped_column(
        Enum(ApprovalDecision, native_enum=False, length=20), nullable=True
    )
    budget_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    budget_minor: Mapped[int] = mapped_column(Integer, nullable=False)
    budget_mode: Mapped[BudgetMode] = mapped_column(
        Enum(BudgetMode, native_enum=False, length=20), default=BudgetMode.DAILY, nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
