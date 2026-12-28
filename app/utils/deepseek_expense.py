"""Balance parsing and daily DeepSeek spend derived from snapshots.

The public DeepSeek API exposes current balance at GET /user/balance.
It does not publish a daily spend history for API keys, so daily spend is
the drop in total balance after adding any top-ups or grants.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


def money(value: Any) -> Decimal:
    """Parse a DeepSeek money string into a Decimal."""
    try:
        return Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def format_money(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def parse_balance_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize GET /user/balance into one primary wallet."""
    infos = payload.get("balance_infos") if isinstance(payload, dict) else None
    rows = [row for row in (infos or []) if isinstance(row, dict)]
    chosen = rows[0] if rows else {}
    for row in rows:
        if money(row.get("total_balance")) > 0:
            chosen = row
            break
    return {
        "is_available": bool(payload.get("is_available")) if isinstance(payload, dict) else False,
        "currency": str(chosen.get("currency") or "USD"),
        "total_balance": format_money(money(chosen.get("total_balance"))),
        "granted_balance": format_money(money(chosen.get("granted_balance"))),
        "topped_up_balance": format_money(money(chosen.get("topped_up_balance"))),
    }


def snapshot_spend(start: dict[str, Any], end: dict[str, Any]) -> Decimal:
    """Spend between two snapshots, ignoring top-ups and new grants."""
    added = max(money(end.get("topped_up_balance")) - money(start.get("topped_up_balance")), Decimal("0"))
    added += max(money(end.get("granted_balance")) - money(start.get("granted_balance")), Decimal("0"))
    spent = money(start.get("total_balance")) + added - money(end.get("total_balance"))
    return spent if spent > 0 else Decimal("0")


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def usage_counts(usage: dict[str, Any] | None) -> tuple[int, int, int]:
    data = usage if isinstance(usage, dict) else {}
    prompt = int(data.get("prompt_tokens") or 0)
    completion = int(data.get("completion_tokens") or 0)
    total = int(data.get("total_tokens") or (prompt + completion))
    return prompt, completion, total
