"""Community inbox models: conversations, messages, classification, replies.

Raw webhook events (deduped in integrations.meta router) are materialized
into conversations/messages by app.community.service.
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
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ConversationStatus(StrEnum):
    OPEN = "open"
    HIDDEN = "hidden"
    DELETED = "deleted"


class MessageDirection(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"


class MessageOrigin(StrEnum):
    COMMENT = "comment"
    REPLY = "reply"


class MessageVisibility(StrEnum):
    VISIBLE = "visible"
    HIDDEN = "hidden"
    FLAGGED = "flagged"


class InboxConversation(Base):
    __tablename__ = "inbox_conversations"
    __table_args__ = (
        UniqueConstraint("organization_id", "external_thread_id", name="uq_conv_org_thread"),
        Index("ix_conv_org_status", "organization_id", "status"),
        Index("ix_conv_assigned", "assigned_admin_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=False
    )
    external_thread_id: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[ConversationStatus] = mapped_column(
        Enum(ConversationStatus, native_enum=False, length=16), default=ConversationStatus.OPEN, nullable=False
    )
    subject_customer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    external_customer_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    first_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    preferences: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)  # language, tags etc.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), onupdate=func.now(), nullable=True)


class InboxMessage(Base):
    __tablename__ = "inbox_messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "external_event_id", name="uq_msg_conv_external"),
        Index("ix_messages_conv", "conversation_id", "created_at"),
        Index("ix_messages_unanswered", "conversation_id", "needs_attention"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inbox_conversations.id", ondelete="CASCADE"), nullable=False
    )
    external_event_id: Mapped[str] = mapped_column(String(200), nullable=False)
    direction: Mapped[MessageDirection] = mapped_column(
        Enum(MessageDirection, native_enum=False, length=16), nullable=False
    )
    origin: Mapped[MessageOrigin] = mapped_column(
        Enum(MessageOrigin, native_enum=False, length=16), nullable=False
    )
    message_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_media: Mapped[str | None] = mapped_column(Text, nullable=True)  # Facebook-CDN url when applicable
    external_author_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    external_author_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    external_message_id: Mapped[str | None] = mapped_column(String(200), nullable=True)  # comment/post id on FB
    parent_external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)   # threaded replies
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    needs_attention: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    visibility: Mapped[MessageVisibility] = mapped_column(
        Enum(MessageVisibility, native_enum=False, length=16), default=MessageVisibility.VISIBLE, nullable=False
    )
    classification: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    generated_reply_ids: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)


class InboxFAQBinding(Base):
    """FAQ automation config per conversation type: auto-answer or human-approved replies."""

    __tablename__ = "inbox_faq_bindings"
    __table_args__ = (
        UniqueConstraint("organization_id", "conversation_category", name="uq_faq_org_category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    conversation_category: Mapped[str] = mapped_column(String(60), nullable=False)
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("social_pages.id", ondelete="CASCADE"), nullable=True
    )
    mode: Mapped[str] = mapped_column(
        Enum("human_approved", "hidden", native_enum=False, length=24), default="human_approved", nullable=False
    )  # hidden == disabled
    training_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
