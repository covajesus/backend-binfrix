"""Monthly license billing windows (calendar anniversary) and free auto-renew."""

from __future__ import annotations

from calendar import monthrange
from datetime import date

from sqlalchemy.orm import Session

from app.models.license import TenantLicense


def add_calendar_month(value: date) -> date:
    """Advance one calendar month, clamping the day (e.g. Jan 31 → Feb 28)."""
    year = value.year + (1 if value.month == 12 else 0)
    month = 1 if value.month == 12 else value.month + 1
    last_day = monthrange(year, month)[1]
    return date(year, month, min(value.day, last_day))


def initial_monthly_period(start: date | None = None) -> tuple[date, date]:
    """Return (starts_at, ends_at) for a one-month window starting today (or start)."""
    starts_at = start or date.today()
    ends_at = add_calendar_month(starts_at)
    return starts_at, ends_at


def ensure_free_monthly_license(db: Session, license_row: TenantLicense | None) -> TenantLicense | None:
    """
    Automatic extension is disabled so an expired license can enter
    the grace window, close the store, and require a payment proof.
    """
    return license_row
