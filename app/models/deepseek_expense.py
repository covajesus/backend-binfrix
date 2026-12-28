"""DeepSeek balance snapshots and per-request token usage, scoped by tenant."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DeepSeekBalanceSnapshot(Base):
    """Point-in-time DeepSeek wallet balance for one tenant API key."""

    __tablename__ = "deepseek_balance_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    total_balance: Mapped[str] = mapped_column(String(32), default="0")
    granted_balance: Mapped[str] = mapped_column(String(32), default="0")
    topped_up_balance: Mapped[str] = mapped_column(String(32), default="0")
    is_available: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class DeepSeekUsageEvent(Base):
    """Token usage returned by one DeepSeek chat completion."""

    __tablename__ = "deepseek_usage_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    model: Mapped[str] = mapped_column(String(80), default="")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
