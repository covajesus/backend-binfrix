"""Checkout validation and order-status transitions that notify the customer."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.order import Order
from app.services.order_email_service import OrderEmailService
from app.utils.order_status import (
    ORDER_CONFIRMED,
    ORDER_PROCESSING,
    normalize_order_status,
)


class OrderLifecycleService:
    """Keeps public checkout data complete and emails status changes."""

    def __init__(self, db: Session):
        self.db = db
        self.emails = OrderEmailService(db)

    def require_checkout_contact(
        self,
        *,
        customer_name: str,
        customer_email: str,
        customer_phone: str,
        shipping_address: str,
        city: str,
    ) -> None:
        """Require name, email, phone, address, and city before creating the order."""
        missing = []
        if not (customer_name or "").strip():
            missing.append("nombre")
        if not (customer_email or "").strip():
            missing.append("correo")
        if not (customer_phone or "").strip():
            missing.append("teléfono")
        if not (shipping_address or "").strip():
            missing.append("dirección")
        if not (city or "").strip():
            missing.append("ciudad")
        if missing:
            raise AppError("Completa todos los datos de la compra: " + ", ".join(missing))
        email = (customer_email or "").strip()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise AppError("Ingresa un correo válido")

    def mark_confirmed_if_paid(self, order: Order) -> bool:
        """Move a paid order from En proceso to Confirmado. Returns True when it changed."""
        if (order.payment_status or "") != "paid":
            return False
        current = normalize_order_status(order.status)
        if current != ORDER_PROCESSING:
            return False
        order.status = ORDER_CONFIRMED
        return True

    def notify_status_change(self, order: Order, previous_status: str) -> None:
        """Send a status email when the stored status actually changed."""
        if normalize_order_status(previous_status) == normalize_order_status(order.status):
            return
        self.emails.send_status_update(order)
