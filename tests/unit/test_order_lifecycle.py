"""Checkout contact rules, status labels, and purchase email copy."""

from datetime import date
from types import SimpleNamespace

import pytest

from app.core.exceptions import AppError
from app.services.order_email_service import OrderEmailService
from app.services.order_lifecycle_service import OrderLifecycleService
from app.utils.order_status import normalize_order_status, order_status_label


def test_legacy_pending_status_becomes_processing():
    assert normalize_order_status("pending") == "processing"
    assert order_status_label("pending") == "En proceso"
    assert order_status_label("confirmed") == "Confirmado"
    assert order_status_label("shipped") == "En Despacho"
    assert order_status_label("delivered") == "Finalizado"


def test_checkout_requires_complete_contact_data():
    service = OrderLifecycleService(db=None)
    with pytest.raises(AppError):
        service.require_checkout_contact(
            customer_name="Ana Pérez",
            customer_email="ana@example.com",
            customer_phone="",
            shipping_address="Calle 1",
            city="Tegucigalpa",
        )


def test_purchase_email_includes_order_and_status():
    captured = {}

    class FakeMailer:
        def send(self, to_email, subject, text_body, html_body):
            captured["to"] = to_email
            captured["subject"] = subject
            captured["text"] = text_body
            captured["html"] = html_body
            return True

    class FakeQuery:
        def filter(self, *_args, **_kwargs):
            return self

        def first(self):
            return SimpleNamespace(google_shopping_currency="HNL")

    class FakeDb:
        def get(self, _model, _id):
            return SimpleNamespace(name="Comfy")

        def query(self, _model):
            return FakeQuery()

    order = SimpleNamespace(
        tenant_id="tenant-a",
        order_number="PED-0099",
        status="processing",
        customer_name="Ana Pérez",
        customer_email="ana@example.com",
        customer_phone="+50499999999",
        shipping_address="Col. Palmira",
        city="Tegucigalpa",
        items=[{"product_title": "Sofá", "quantity": 1, "unit_price": 5700}],
        total=5700,
        created_at=date.today(),
    )

    sent = OrderEmailService(FakeDb(), mailer=FakeMailer()).send_purchase_confirmation(order)

    assert sent is True
    assert captured["to"] == "ana@example.com"
    assert "PED-0099" in captured["subject"]
    assert "En proceso" in captured["text"]
    assert "Sofá" in captured["html"]
    assert "HNL 5.700" in captured["html"]
