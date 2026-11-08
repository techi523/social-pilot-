"""Social accounts, connected pages, encrypted tokens, webhook events."""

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
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class AccountStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"
    ERROR = "error"


class TokenType(StrEnum):
    USER_LONG_LIVED = "user_long_lived"
    PAGE = "page"


class OAuthTokenPurpose(StrEnum):
    ACCOUNT_TOKEN = "account_token"
    PAGE_TOKEN = "page_token"


class SocialAccount(Base):
    """A connected external platform account (Facebook user via our app)."""

    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint("organization_id", "platform", "external_user_id", name="uq_socialaccount_org_platform_external"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(40), nullable=False, default="facebook")
    external_user_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    connected_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, native_enum=False, length=20), default=AccountStatus.ACTIVE, nullable=False
    )
    last_health_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    pages: Mapped[list["SocialPage"]] = relationship(back_populates="account", cascade="all, delete-orphan")


class SocialPage(Base):
    __tablename__ = "social_pages"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_page_id", name="uq_socialpage_org_external"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(40), default="facebook", nullable=False)
    external_page_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tasks: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # Branding + strategy (Page Factory fills these in)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    brand_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    content_strategy: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[AccountStatus] = mapped_column(
        Enum(AccountStatus, native_enum=False, length=20), default=AccountStatus.ACTIVE, nullable=False
    )
    is_selected: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_reauth_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account: Mapped[SocialAccount] = relationship(back_populates="pages")


class OAuthToken(Base):
    """Encrypted-at-rest platform tokens (AES-256-GCM)."""

    __tablename__ = "oauth_tokens"
    __table_args__ = (
        Index("ix_oauthtokens_page", "social_page_id"),
        Index("ix_oauthtokens_account", "social_account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    social_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=True
    )
    social_page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=True
    )
    purpose: Mapped[OAuthTokenPurpose] = mapped_column(
        Enum(OAuthTokenPurpose, native_enum=False, length=40), nullable=False
    )
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)  # v1 envelope
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scopes: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WebhookEvent(Base):
    """Raw webhook deliveries, deduplicated by (source, external_event_id)."""

    __tablename__ = "webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    external_event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    signature_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("source", "external_event_id", name="uq_webkookevents_source_external"),
    )
