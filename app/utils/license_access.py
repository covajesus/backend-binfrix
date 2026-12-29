"""License expiry, two-day grace, store closure, and admin lock."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.models.license import TenantLicense

GRACE_DAYS = 2
ECOMMERCE_PRODUCTS = ("ecommerce-b2c", "ecommerce-b2b")
DEACTIVATION_OPEN = frozenset({"requested", "payment_submitted", "approved", "completed"})

STORE_CLOSED_PAYMENT_TITLE = "Tienda temporalmente cerrada"
STORE_CLOSED_PAYMENT_MESSAGE = (
    "Esta tienda se encuentra cerrada porque el pago de la licencia está pendiente. "
    "El catálogo y los pedidos permanecerán inactivos hasta que el servicio quede regularizado."
)
STORE_CLOSED_DEACTIVATION_TITLE = "Tienda cerrada"
STORE_CLOSED_DEACTIVATION_MESSAGE = (
    "Esta tienda se encuentra cerrada porque se solicitó la desvinculación del servicio. "
    "El catálogo y los pedidos no están disponibles."
)
CHAT_CLOSED_PAYMENT = (
    "Hola. En este momento la tienda está cerrada por falta de pago de la licencia, "
    "por lo que no podemos atender pedidos ni consultas comerciales. "
    "Agradecemos tu comprensión."
)
CHAT_CLOSED_DEACTIVATION = (
    "Hola. En este momento la tienda está cerrada porque el servicio se encuentra "
    "en proceso de desvinculación. No podemos atender pedidos ni consultas comerciales. "
    "Agradecemos tu comprensión."
)


@dataclass(frozen=True)
class LicensePhase:
    """Current commercial phase of one license."""

    name: str
    days_remaining: int | None
    grace_days_left: int


def license_phase(license_row: TenantLicense | None, today: date | None = None) -> LicensePhase:
    """Return current, grace, locked, or inactive for one license."""
    current = today or date.today()
    if license_row is None or license_row.status != "active":
        return LicensePhase("inactive", None, 0)
    if license_row.starts_at and license_row.starts_at > current:
        return LicensePhase("inactive", None, 0)
    if license_row.ends_at is None:
        return LicensePhase("current", None, 0)
    days_remaining = (license_row.ends_at - current).days
    if days_remaining >= 0:
        return LicensePhase("current", days_remaining, 0)
    overdue_days = (current - license_row.ends_at).days
    if overdue_days <= GRACE_DAYS:
        return LicensePhase("grace", days_remaining, GRACE_DAYS - overdue_days + 1)
    return LicensePhase("locked", days_remaining, 0)


def is_license_usable(license_row: TenantLicense | None, today: date | None = None) -> bool:
    """Admin panel stays usable while the license is current or inside the grace window."""
    return license_phase(license_row, today).name in {"current", "grace"}


def ecommerce_license(licenses: list[TenantLicense]) -> TenantLicense | None:
    """Prefer the B2C ecommerce license, then B2B."""
    by_product = {row.platform_product_id: row for row in licenses}
    for product_id in ECOMMERCE_PRODUCTS:
        if product_id in by_product:
            return by_product[product_id]
    return licenses[0] if licenses else None


def deactivation_closes_store(status: str | None) -> bool:
    return (status or "none") in DEACTIVATION_OPEN
