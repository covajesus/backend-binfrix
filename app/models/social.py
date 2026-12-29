"""Facebook and Instagram inbox models, scoped by tenant."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SocialConversation(Base):
    """One customer thread on Facebook Messenger, Instagram DM, or a post comment."""

    __tablename__ = "social_conversations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "channel",
            "thread_type",
            "external_user_id",
            "post_id",
            name="uq_social_conversations_tenant_thread",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    thread_type: Mapped[str] = mapped_column(String(16), default="message", index=True)
    external_user_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    post_id: Mapped[str] = mapped_column(String(80), default="")
    contact_name: Mapped[str] = mapped_column(String(160), default="")
    last_message: Mapped[str] = mapped_column(Text, default="")
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    needs_human: Mapped[bool] = mapped_column(Boolean, default=False)
    handoff_reason: Mapped[str] = mapped_column(String(32), default="")
    bot_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    bot_solo_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    messages: Mapped[list["SocialMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="SocialMessage.created_at.desc()",
    )


class SocialMessage(Base):
    """Inbound or outbound social message stored for the admin inbox."""

    __tablename__ = "social_messages"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "external_message_id",
            name="uq_social_messages_tenant_external_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("social_conversations.id"), index=True
    )
    external_message_id: Mapped[str] = mapped_column(String(128), default="")
    direction: Mapped[str] = mapped_column(String(16), default="inbound")
    sender: Mapped[str] = mapped_column(String(16), default="customer")
    body: Mapped[str] = mapped_column(Text, default="")
    message_type: Mapped[str] = mapped_column(String(32), default="text")
    media_url: Mapped[str] = mapped_column(String(1024), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    conversation: Mapped[SocialConversation] = relationship(back_populates="messages")
