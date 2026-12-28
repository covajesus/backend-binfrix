"""Stored WhatsApp agent prompt, FAQs, and per-chat bot switch."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.schemas.whatsapp import WhatsAppBotFaqIn
from app.services.whatsapp_bot_config_service import WhatsAppBotConfigService
from app.services.whatsapp_bot_service import WhatsAppBotService
from app.utils.whatsapp_bot_prompt import render_default_prompt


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
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def _seed(db):
    db.add(Tenant(id="tenant-a", name="Comfy", slug="comfy"))
    db.flush()
    db.add(
        StoreSettings(
            tenant_id="tenant-a",
            whatsapp_cloud_enabled=True,
            whatsapp_phone_number_id="104",
            whatsapp_meta_access_token="meta",
            whatsapp_verify_token="verify",
            whatsapp_bot_enabled=True,
            deepseek_api_key="tenant-key",
        )
    )
    db.commit()


def test_default_prompt_is_saved_and_asks_for_product_type(db):
    _seed(db)
    prompt = WhatsAppBotConfigService(db, "tenant-a").get_prompt()
    assert prompt.body == render_default_prompt("Comfy")
    assert "sábana" in prompt.body
    assert "talla" in prompt.body


def test_custom_prompt_is_kept(db):
    _seed(db)
    service = WhatsAppBotConfigService(db, "tenant-a")
    service.update_prompt("Eres el vendedor de Comfy y siempre confirmas la talla antes del precio.")
    assert "confirmas la talla" in service.prompt_text()


def test_faq_search_stays_inside_tenant(db):
    _seed(db)
    db.add(Tenant(id="tenant-b", name="Otra", slug="otra"))
    db.commit()
    WhatsAppBotConfigService(db, "tenant-a").create_faq(
        WhatsAppBotFaqIn(question="Hacen envíos?", answer="Sí, a todo Honduras.")
    )
    WhatsAppBotConfigService(db, "tenant-b").create_faq(
        WhatsAppBotFaqIn(question="Hacen envíos?", answer="Solo retiro en tienda.")
    )
    result = WhatsAppBotConfigService(db, "tenant-a").search_faqs("envíos")
    assert result["count"] == 1
    assert "Honduras" in result["faqs"][0]["answer"]


def test_bot_skips_chat_when_conversation_bot_is_off(db, monkeypatch):
    _seed(db)
    conversation = WhatsAppConversation(
        tenant_id="tenant-a",
        phone="50488887777",
        contact_name="Ana",
        bot_enabled=False,
    )
    db.add(conversation)
    db.flush()
    db.add(
        WhatsAppMessage(
            tenant_id="tenant-a",
            conversation_id=conversation.id,
            wa_message_id="wamid.off",
            direction="inbound",
            sender="customer",
            body="Hola",
            message_type="text",
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    def fail_reply(self, conv_id, text):
        raise AssertionError("Bot must stay silent when the chat switch is off")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fail_reply,
    )
    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation.id])
    assert replied == 0
