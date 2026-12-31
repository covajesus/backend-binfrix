"""Public transfer checkout stores a receipt and a pending payment."""

from datetime import date

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.exceptions import AppError
from app.db.base import Base
from app.models.order import Order
from app.models.payment import Payment
from app.models.tenant import Tenant
from app.services.payment_proof_service import PaymentProofService

PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    monkeypatch.setattr("app.services.media_service.MEDIA_DIR", tmp_path)
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def test_attach_proof_creates_pending_transfer_payment(db):
    db.add(Tenant(id="tenant-a", name="Comfy", slug="comfy", status="active"))
    db.flush()
    db.add(
        Order(
            id="order-1",
            tenant_id="tenant-a",
            order_number="PED-0001",
            customer_name="Ana",
            customer_email="ana@example.com",
            payment_method="transfer",
            payment_status="pending",
            items=[],
            total=5700,
            created_at=date.today(),
        )
    )
    db.commit()

    order = PaymentProofService(db).attach_proof(
        "comfy",
        "order-1",
        PNG_BYTES,
        "ana@example.com",
    )
    payment = db.query(Payment).filter(Payment.order_id == "order-1").one()

    assert order.payment_proof_url
    assert payment.method == "transfer"
    assert payment.status == "pending"
    assert payment.proof_url == order.payment_proof_url
    assert payment.amount == 5700
    assert payment.paid_at == date.today()


def test_attach_proof_rejects_non_transfer_orders(db):
    db.add(Tenant(id="tenant-a", name="Comfy", slug="comfy", status="active"))
    db.flush()
    db.add(
        Order(
            id="order-2",
            tenant_id="tenant-a",
            order_number="PED-0002",
            customer_name="Ana",
            customer_email="ana@example.com",
            payment_method="webpay",
            items=[],
            total=1000,
            created_at=date.today(),
        )
    )
    db.commit()

    with pytest.raises(AppError):
        PaymentProofService(db).attach_proof("comfy", "order-2", PNG_BYTES, "ana@example.com")
