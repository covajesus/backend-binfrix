"""DeepSeek remaining balance and day-by-day spend for one tenant."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.deepseek_expense import DeepSeekBalanceSnapshot, DeepSeekUsageEvent
from app.models.store_settings import StoreSettings
from app.repositories.deepseek_expense_repository import (
    DeepSeekBalanceRepository,
    DeepSeekUsageRepository,
)
from app.schemas.deepseek_expense import (
    DeepSeekBalanceOut,
    DeepSeekExpenseDayOut,
    DeepSeekExpenseReportOut,
)
from app.services.base import BaseService
from app.services.deepseek_client import DeepSeekClient
from app.utils.deepseek_expense import (
    as_utc,
    day_bounds,
    format_money,
    money,
    snapshot_spend,
    usage_counts,
)

SNAPSHOT_MIN_INTERVAL = timedelta(minutes=5)


class DeepSeekExpenseService(BaseService):
    """Reads the tenant DeepSeek wallet and builds the daily expense report."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.balances = DeepSeekBalanceRepository(db, tenant_id)
        self.usage = DeepSeekUsageRepository(db, tenant_id)

    def record_completion(self, model: str, usage: dict[str, Any] | None) -> None:
        """Persist token counts from one chat completion."""
        prompt, completion, total = usage_counts(usage)
        self.usage.add(
            DeepSeekUsageEvent(
                tenant_id=self.tenant_id,
                model=(model or "")[:80],
                prompt_tokens=prompt,
                completion_tokens=completion,
                total_tokens=total,
            )
        )
        self.commit()

    def get_report(self, days: int = 30) -> DeepSeekExpenseReportOut:
        """Live remaining balance plus daily spend for the requested window."""
        window = max(1, min(int(days or 30), 90))
        settings = self._settings()
        api_key = (getattr(settings, "deepseek_api_key", None) or "").strip() if settings else ""
        if not api_key:
            return DeepSeekExpenseReportOut(configured=False)

        live = DeepSeekClient(api_key).balance()
        self._maybe_snapshot(live)
        today = datetime.now(timezone.utc).date()
        start_day = today - timedelta(days=window - 1)
        start_at, _ = day_bounds(start_day)
        prior = self.balances.last_before(start_at)
        snapshots = ([prior] if prior is not None else []) + self.balances.list_since(start_at)
        events = self.usage.list_since(start_at)
        days_out: list[DeepSeekExpenseDayOut] = []
        period_spend = Decimal("0")
        period_tokens = 0
        today_spend = Decimal("0")
        currency = live["currency"]

        for offset in range(window):
            day = start_day + timedelta(days=offset)
            day_start, day_end = day_bounds(day)
            opening = self._opening_snapshot(snapshots, day_start)
            closing = self._closing_snapshot(snapshots, day_start, day_end)
            if day == today:
                closing = {
                    "total_balance": live["total_balance"],
                    "granted_balance": live["granted_balance"],
                    "topped_up_balance": live["topped_up_balance"],
                }
            spend = snapshot_spend(opening, closing) if opening and closing else Decimal("0")
            day_events = [
                event
                for event in events
                if day_start <= as_utc(event.created_at) < day_end
            ]
            tokens = sum(int(event.total_tokens or 0) for event in day_events)
            period_spend += spend
            period_tokens += tokens
            if day == today:
                today_spend = spend
            days_out.append(
                DeepSeekExpenseDayOut(
                    date=day.isoformat(),
                    spend=format_money(spend),
                    currency=currency,
                    opening_balance=format_money(money((opening or {}).get("total_balance"))),
                    closing_balance=format_money(money((closing or live).get("total_balance"))),
                    prompt_tokens=sum(int(event.prompt_tokens or 0) for event in day_events),
                    completion_tokens=sum(int(event.completion_tokens or 0) for event in day_events),
                    total_tokens=tokens,
                    requests=len(day_events),
                )
            )

        return DeepSeekExpenseReportOut(
            configured=True,
            is_available=bool(live["is_available"]),
            balance=DeepSeekBalanceOut(
                currency=currency,
                total_balance=live["total_balance"],
                granted_balance=live["granted_balance"],
                topped_up_balance=live["topped_up_balance"],
            ),
            today_spend=format_money(today_spend),
            period_spend=format_money(period_spend),
            period_tokens=period_tokens,
            days=list(reversed(days_out)),
        )

    def _settings(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def _maybe_snapshot(self, live: dict[str, Any]) -> None:
        latest = self.balances.latest()
        now = datetime.now(timezone.utc)
        if latest is not None:
            captured = as_utc(latest.captured_at)
            same = (
                latest.currency == live["currency"]
                and latest.total_balance == live["total_balance"]
                and latest.granted_balance == live["granted_balance"]
                and latest.topped_up_balance == live["topped_up_balance"]
            )
            if same and now - captured < SNAPSHOT_MIN_INTERVAL:
                return
        self.balances.add(
            DeepSeekBalanceSnapshot(
                tenant_id=self.tenant_id,
                currency=live["currency"],
                total_balance=live["total_balance"],
                granted_balance=live["granted_balance"],
                topped_up_balance=live["topped_up_balance"],
                is_available=bool(live["is_available"]),
                captured_at=now,
            )
        )
        self.commit()

    def _opening_snapshot(
        self,
        snapshots: list[DeepSeekBalanceSnapshot],
        day_start: datetime,
    ) -> dict[str, Any] | None:
        previous = None
        first_of_day = None
        for row in snapshots:
            captured = as_utc(row.captured_at)
            if captured < day_start:
                previous = row
            elif first_of_day is None:
                first_of_day = row
                break
        chosen = previous or first_of_day
        return self._snapshot_dict(chosen) if chosen else None

    def _closing_snapshot(
        self,
        snapshots: list[DeepSeekBalanceSnapshot],
        day_start: datetime,
        day_end: datetime,
    ) -> dict[str, Any] | None:
        chosen = None
        for row in snapshots:
            captured = as_utc(row.captured_at)
            if day_start <= captured < day_end:
                chosen = row
        return self._snapshot_dict(chosen) if chosen else None

    def _snapshot_dict(self, row: DeepSeekBalanceSnapshot) -> dict[str, Any]:
        return {
            "total_balance": row.total_balance,
            "granted_balance": row.granted_balance,
            "topped_up_balance": row.topped_up_balance,
        }
