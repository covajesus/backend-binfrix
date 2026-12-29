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


def test_rewritten_default_prompt_is_kept_without_catalog_keywords(db):
    _seed(db)
    service = WhatsAppBotConfigService(db, "tenant-a")
    custom = (
        "Eres el asistente virtual de ventas de Comfy en WhatsApp.\n"
        "Atiende con calma, confirma el pedido y no inventes precios."
    )
    service.update_prompt(custom)
    assert service.get_prompt().body == custom
    assert "Atiende con calma" in service.prompt_text()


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


def test_channel_brains_keep_separate_prompts_and_faqs(db):
    _seed(db)
    whatsapp = WhatsAppBotConfigService(db, "tenant-a", "whatsapp")
    facebook = WhatsAppBotConfigService(db, "tenant-a", "facebook")
    instagram = WhatsAppBotConfigService(db, "tenant-a", "instagram")

    whatsapp.update_prompt("Eres el vendedor de Comfy en WhatsApp y confirmas la talla.")
    facebook.update_prompt("Eres el vendedor de Comfy en Facebook y respondes comentarios.")
    instagram.update_prompt("Eres el vendedor de Comfy en Instagram y respondes Direct.")

    assert "WhatsApp" in whatsapp.prompt_text()
    assert "Facebook" in facebook.prompt_text()
    assert "Instagram" in instagram.prompt_text()
    assert "WhatsApp" not in facebook.prompt_text()
    assert facebook.get_prompt().body.startswith("Eres el vendedor de Comfy en Facebook")

    whatsapp.create_faq(WhatsAppBotFaqIn(question="Hacen envíos?", answer="Sí, por WhatsApp."))
    facebook.create_faq(WhatsAppBotFaqIn(question="Hacen envíos?", answer="Sí, por Facebook."))
    assert whatsapp.search_faqs("envíos")["faqs"][0]["answer"] == "Sí, por WhatsApp."
    assert facebook.search_faqs("envíos")["faqs"][0]["answer"] == "Sí, por Facebook."
    assert instagram.search_faqs("envíos")["count"] == 0
    assert "Facebook" in render_default_prompt("Comfy", "facebook")
    assert "Instagram" in render_default_prompt("Comfy", "instagram")
    assert "WhatsApp" in render_default_prompt("Comfy")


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


def test_bot_can_reply_on_one_chat_when_global_switch_is_off(db, monkeypatch):
    _seed(db)
    settings = db.query(StoreSettings).filter(StoreSettings.tenant_id == "tenant-a").one()
    settings.whatsapp_bot_enabled = False
    conversation = WhatsAppConversation(
        tenant_id="tenant-a",
        phone="50488887777",
        contact_name="Jesus",
        bot_enabled=True,
        bot_solo_enabled=True,
    )
    db.add(conversation)
    db.flush()
    db.add(
        WhatsAppMessage(
            tenant_id="tenant-a",
            conversation_id=conversation.id,
            wa_message_id="wamid.solo",
            direction="inbound",
            sender="customer",
            body="Hola",
            message_type="text",
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    def fake_reply(self, conv_id, text):
        return None

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        WhatsAppBotService,
        "_reply_one",
        lambda self, row, conversation_id: True,
    )
    from app.services.product_catalog_mcp_service import conversation_bot_allowed

    assert conversation_bot_allowed(settings, conversation) is True
    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation.id])
    assert replied == 1


def test_bot_stays_silent_on_other_chats_when_global_switch_is_off(db, monkeypatch):
    _seed(db)
    settings = db.query(StoreSettings).filter(StoreSettings.tenant_id == "tenant-a").one()
    settings.whatsapp_bot_enabled = False
    conversation = WhatsAppConversation(
        tenant_id="tenant-a",
        phone="50488886666",
        contact_name="Ana",
        bot_enabled=True,
        bot_solo_enabled=False,
    )
    db.add(conversation)
    db.flush()
    db.add(
        WhatsAppMessage(
            tenant_id="tenant-a",
            conversation_id=conversation.id,
            wa_message_id="wamid.other",
            direction="inbound",
            sender="customer",
            body="Hola",
            message_type="text",
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()

    def fail_reply(self, conv_id, text):
        raise AssertionError("Bot must stay silent on chats that are not enabled for testing")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fail_reply,
    )
    from app.services.product_catalog_mcp_service import conversation_bot_allowed

    assert conversation_bot_allowed(settings, conversation) is False
    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation.id])
    assert replied == 0
