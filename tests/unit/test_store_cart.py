"""Persistent carts survive a new request and keep reminder eligibility."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.customer import Customer
from app.models.store_cart import StoreCart
from app.models.tenant import Tenant
from app.schemas.store_cart import StoreCartItemIn, StoreCartUpdate
from app.services.store_cart_service import StoreCartService


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Tenant(id="tenant-a", name="Comfy", slug="comfy", status="active"))
    session.commit()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def test_saved_cart_returns_on_the_next_read(db):
    service = StoreCartService(db)
    saved = service.save_cart(
        "comfy",
        StoreCartUpdate(
            customer_email="ana@example.com",
            items=[
                StoreCartItemIn(
                    productId="prod-1",
                    name="Sofá",
                    price=5700,
                    quantity=2,
                )
            ],
        ),
    )

    loaded = service.get_cart("comfy", saved.cart_id)
    assert loaded.cart_id == saved.cart_id
    assert loaded.items[0]["name"] == "Sofá"
    assert loaded.items[0]["quantity"] == 2
    assert loaded.customer_email == "ana@example.com"

    cart = db.get(StoreCart, saved.cart_id)
    cart.updated_at = datetime.now(timezone.utc) - timedelta(days=40)
    db.commit()
    still_there = service.get_cart("comfy", saved.cart_id)
    assert still_there.items[0]["name"] == "Sofá"


def _signed_in_customer(db):
    customer = Customer(
        id="cust-1",
        tenant_id="tenant-a",
        first_name="Ana",
        last_name="Lopez",
        email="ana@example.com",
        created_at=date.today(),
    )
    db.add(customer)
    db.commit()
    return customer


def test_idle_guest_cart_without_email_is_not_reminded(db, monkeypatch):
    service = StoreCartService(db)
    saved = service.save_cart(
        "comfy",
        StoreCartUpdate(
            items=[StoreCartItemIn(productId="prod-1", name="Sofá", price=5700, quantity=1)],
        ),
    )
    cart = db.get(StoreCart, saved.cart_id)
    cart.updated_at = datetime.now(timezone.utc) - timedelta(hours=5)
    db.commit()
    monkeypatch.setattr(StoreCartService, "_send_reminder", lambda self, cart: True)
    assert service.send_due_reminders() == 0


def test_idle_guest_cart_with_checkout_email_is_reminded(db, monkeypatch):
    service = StoreCartService(db)
    saved = service.save_cart(
        "comfy",
        StoreCartUpdate(
            customer_email="guest@example.com",
            items=[StoreCartItemIn(productId="prod-1", name="Sofá", price=5700, quantity=1)],
        ),
    )
    cart = db.get(StoreCart, saved.cart_id)
    cart.updated_at = datetime.now(timezone.utc) - timedelta(hours=5)
    db.commit()

    sent = {}

    def fake_send(self, cart):
        sent["email"] = cart.customer_email
        return True

    monkeypatch.setattr(StoreCartService, "_send_reminder", fake_send)
    assert service.send_due_reminders() == 1
    assert sent["email"] == "guest@example.com"


def test_idle_cart_is_due_for_a_reminder(db, monkeypatch):
    customer = _signed_in_customer(db)
    service = StoreCartService(db)
    saved = service.save_cart(
        "comfy",
        StoreCartUpdate(
            items=[StoreCartItemIn(productId="prod-1", name="Sofá", price=5700, quantity=1)],
        ),
        customer,
    )
    cart = db.get(StoreCart, saved.cart_id)
    cart.updated_at = datetime.now(timezone.utc) - timedelta(hours=5)
    db.commit()

    sent = {}

    def fake_send(self, cart):
        sent["email"] = cart.customer_email
        return True

    monkeypatch.setattr(StoreCartService, "_send_reminder", fake_send)
    assert service.send_due_reminders() == 1
    assert sent["email"] == "ana@example.com"


def test_fresh_cart_is_not_reminded_yet(db, monkeypatch):
    customer = _signed_in_customer(db)
    service = StoreCartService(db)
    service.save_cart(
        "comfy",
        StoreCartUpdate(
            items=[StoreCartItemIn(productId="prod-1", name="Sofá", price=5700, quantity=1)],
        ),
        customer,
    )
    monkeypatch.setattr(StoreCartService, "_send_reminder", lambda self, cart: True)
    assert service.send_due_reminders() == 0
