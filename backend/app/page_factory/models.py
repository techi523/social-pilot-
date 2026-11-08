"""Page Factory models: creation requests (assisted manual creation)."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PageCreationStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_MANUAL_CREATION = "awaiting_manual_creation"
    CREATED_MANUALLY = "created_manually"
    CONNECTED = "connected"
    API_ATTEMPTED = "api_attempted"
    API_REJECTED = "api_rejected"
    CANCELLED = "cancelled"


class PageCreationRequest(Base):
    """A guided Page creation request.

    Reality per Meta's current API contract: creating a Page through the Graph
    API (POST /{user_id}/accounts) is only permitted for test users and
    apps allowlisted by Meta. This request either serves as an assisted
    checklist + configuration plan awaiting a manual Page creation, or a
    record of an API attempt's eligibility result. Success is NEVER
    simulated: status stays AWAITING_MANUAL_CREATION until an authorized
    OAuth re-connection supplies the real Page.
    """

    __tablename__ = "page_creation_requests"
    __table_args__ = (
        Index("ix_pcr_org_status", "organization_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    page_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    about: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(String(400), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    location: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    profile_image_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    cover_image_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    branding: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    initial_strategy: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[PageCreationStatus] = mapped_column(
        Enum(PageCreationStatus, native_enum=False, length=40), default=PageCreationStatus.DRAFT, nullable=False
    )
    api_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    api_attempt_error: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    connected_page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="SET NULL"), nullable=True
    )
    manual_steps_completed: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)
