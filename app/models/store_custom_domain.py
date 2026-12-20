"""Custom hostname attached to a tenant storefront."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StoreCustomDomain(Base):
    """One optional custom domain per tenant. DNS is the only merchant step."""

    __tablename__ = "store_custom_domains"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_store_custom_domains_tenant"),
        UniqueConstraint("hostname", name="uq_store_custom_domains_hostname"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    hostname: Mapped[str] = mapped_column(String(255), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    verification_token: Mapped[str] = mapped_column(String(64), default="")
    last_error: Mapped[str] = mapped_column(String(255), default="")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
