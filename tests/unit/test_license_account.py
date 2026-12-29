"""License grace, store closure, deactivation, and closed-store chat replies."""

from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.license import TenantLicense
from app.models.platform_product import PlatformProduct
from app.models.social import SocialConversation, SocialMessage
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.license_account_service import LicenseAccountService
from app.services.social_bot_service import SocialBotService
from app.services.store_service import StoreService
from app.utils.license_access import license_phase


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed(db, ends_at: date, bot: bool = False):
    db.add(PlatformProduct(id="ecommerce-b2c", name="Ecommerce", monthly_amount=1500))
    tenant = Tenant(id="tenant-comfy", name="Comfy", slug="comfy", status="active")
    db.add(tenant)
    db.add(
        TenantLicense(
            tenant_id=tenant.id,
            platform_product_id="ecommerce-b2c",
            status="active",
            ends_at=ends_at,
            monthly_amount=0,
        )
    )
    db.add(
        StoreSettings(
            tenant_id=tenant.id,
            whatsapp_bot_enabled=bot,
            google_shopping_currency="HNL",
        )
    )
    db.commit()
    return tenant


def test_grace_lasts_two_days_after_expiry():
    ends_at = date(2026, 12, 27)
    row = TenantLicense(status="active", ends_at=ends_at, platform_product_id="ecommerce-b2c")
    assert license_phase(row, date(2026, 12, 27)).name == "current"
    assert license_phase(row, date(2026, 12, 28)).name == "grace"
    assert license_phase(row, date(2026, 12, 29)).name == "grace"
    assert license_phase(row, date(2026, 12, 30)).name == "locked"


def test_expired_license_closes_store_and_locks_after_grace():
    db = _session()
    tenant = _seed(db, date.today() - timedelta(days=1))
    account = LicenseAccountService(db).account_for_tenant(tenant.id)
    assert account.phase == "grace"
    assert account.store_closed is True
    assert account.admin_locked is False
    assert "vencida" in account.expired_message

    license_row = db.query(TenantLicense).first()
    license_row.ends_at = date.today() - timedelta(days=3)
    db.commit()
    locked = LicenseAccountService(db).account_for_tenant(tenant.id)
    assert locked.phase == "locked"
    assert locked.admin_locked is True
    assert locked.debt_amount == 1500
    assert locked.licenses[0].monthly_amount == 1500
    assert locked.currency == "USD"
    assert locked.debt_label == "US$ 1,500"
    assert locked.licenses[0].monthly_amount_label == "US$ 1,500"

    try:
        StoreService(db).get_store_info("comfy")
        raise AssertionError("closed store should not return catalog info")
    except Exception as exc:
        assert "cerrada" in str(exc).lower() or "pago" in str(exc).lower()


def test_deactivation_closes_store_immediately():
    db = _session()
    tenant = _seed(db, date.today() + timedelta(days=10))
    service = LicenseAccountService(db)
    account = service.request_deactivation(tenant.id)
    assert account.deactivation_status == "requested"
    assert account.store_closed is True
    assert account.admin_locked is True
    assert account.deactivation_amount == 18000
    availability = service.availability_for_slug("comfy")
    assert availability.closed is True
    assert availability.reason == "deactivation"


def test_bot_license_allows_three_users():
    db = _session()
    tenant = _seed(db, date.today() + timedelta(days=10), bot=True)
    assert LicenseAccountService(db).user_limit_for_tenant(tenant.id) == 3
    db.query(StoreSettings).first().whatsapp_bot_enabled = False
    db.commit()
    assert LicenseAccountService(db).user_limit_for_tenant(tenant.id) == 1


def test_closed_store_skips_comment_replies(monkeypatch):
    db = _session()
    tenant = _seed(db, date.today() - timedelta(days=1))
    conversation = SocialConversation(
        id="comment-1",
        tenant_id=tenant.id,
        channel="facebook",
        thread_type="comment",
        external_user_id="user-1",
        post_id="post-1",
    )
    db.add(conversation)
    db.add(
        SocialMessage(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            direction="inbound",
            sender="customer",
            body="¿Sigue disponible?",
        )
    )
    db.commit()
    sent = []

    def fake_reply(self, conversation_id, body):
        sent.append((conversation_id, body))

    monkeypatch.setattr(SocialBotService, "_history", lambda self, conversation_id: [{"role": "user", "content": "hola"}])
    monkeypatch.setattr(
        "app.services.social_inbox_service.SocialInboxService.reply_as_bot",
        fake_reply,
    )
    replied = SocialBotService(db, tenant.id, "facebook").reply_to_conversations([conversation.id])
    assert replied == 0
    assert sent == []
