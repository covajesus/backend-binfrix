"""Tenant-scoped persistence for DeepSeek balance snapshots and usage events."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models.deepseek_expense import DeepSeekBalanceSnapshot, DeepSeekUsageEvent
from app.repositories.base import BaseRepository


class DeepSeekBalanceRepository(BaseRepository[DeepSeekBalanceSnapshot]):
    model = DeepSeekBalanceSnapshot

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    def latest(self) -> DeepSeekBalanceSnapshot | None:
        return (
            self._base_query()
            .order_by(DeepSeekBalanceSnapshot.captured_at.desc())
            .first()
        )

    def list_since(self, start: datetime) -> list[DeepSeekBalanceSnapshot]:
        return (
            self._base_query()
            .filter(DeepSeekBalanceSnapshot.captured_at >= start)
            .order_by(DeepSeekBalanceSnapshot.captured_at.asc())
            .all()
        )

    def last_before(self, moment: datetime) -> DeepSeekBalanceSnapshot | None:
        return (
            self._base_query()
            .filter(DeepSeekBalanceSnapshot.captured_at < moment)
            .order_by(DeepSeekBalanceSnapshot.captured_at.desc())
            .first()
        )


class DeepSeekUsageRepository(BaseRepository[DeepSeekUsageEvent]):
    model = DeepSeekUsageEvent

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    def list_since(self, start: datetime) -> list[DeepSeekUsageEvent]:
        return (
            self._base_query()
            .filter(DeepSeekUsageEvent.created_at >= start)
            .order_by(DeepSeekUsageEvent.created_at.asc())
            .all()
        )
