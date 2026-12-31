"""Attach a customer transfer receipt to a public store order."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.order import Order
from app.models.payment import Payment
from app.models.tenant import Tenant
from app.services.base import BaseService
from app.services.media_service import MediaService
from app.services.order_email_service import OrderEmailService
from app.services.payment_service import PaymentRepository
from app.utils.payments import generate_payment_number, today

TRANSFER_METHODS = frozenset({"transfer", "transferencia"})


class PaymentProofService(BaseService):
    """Stores a receipt file and keeps the transfer payment pending review."""

    def __init__(self, db: Session):
        super().__init__(db)

    def attach_proof(
        self,
        tenant_slug: str,
        order_id: str,
        content: bytes,
        customer_email: str = "",
    ) -> Order:
        """Save the receipt, link it to the order, and create a pending payment."""
        tenant = (
            self.db.query(Tenant)
            .filter(Tenant.slug == tenant_slug, Tenant.status == "active")
            .first()
        )
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")

        order = (
            self.db.query(Order)
            .filter(Order.id == order_id, Order.tenant_id == tenant.id)
            .first()
        )
        if order is None:
            raise NotFoundError("Pedido no encontrado")

        expected_email = (order.customer_email or "").strip().lower()
        given_email = (customer_email or "").strip().lower()
        if expected_email and given_email and expected_email != given_email:
            raise AppError("El correo no coincide con el pedido", 400)

        method = (order.payment_method or "").strip().lower()
        if method and method not in TRANSFER_METHODS:
            raise AppError("Este pedido no se paga por transferencia", 400)
        if not method:
            notes = (order.notes or "").lower()
            if "transfer" not in notes:
                raise AppError("Este pedido no se paga por transferencia", 400)
            order.payment_method = "transfer"

        already_confirmed = bool(order.payment_proof_url)
        proof_url = MediaService().save_bytes(content)
        order.payment_proof_url = proof_url
        order.payment_status = "pending"

        payments = PaymentRepository(self.db, tenant_id=tenant.id)
        payment = payments.find_latest_for_order(order.id)
        if payment is None:
            payment = Payment(
                tenant_id=tenant.id,
                payment_number=generate_payment_number(payments.count_all()),
                order_id=order.id,
                order_number=order.order_number,
                customer_name=order.customer_name,
                amount=int(order.total or 0),
                method="transfer",
                status="pending",
                proof_url=proof_url,
                notes="Comprobante de transferencia recibido",
                paid_at=today(),
                created_at=today(),
            )
            payments.add(payment)
        else:
            payment.method = "transfer"
            payment.status = "pending"
            payment.proof_url = proof_url
            payment.amount = int(order.total or 0)
            payment.paid_at = today()
            payment.notes = "Comprobante de transferencia recibido"

        self.commit()
        self.db.refresh(order)
        if not already_confirmed:
            OrderEmailService(self.db).send_purchase_confirmation(order)
        return order
