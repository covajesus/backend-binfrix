"""WhatsApp bot greeting, audio, handoff, and catalog notice helpers."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.services.whatsapp_bot_service import WhatsAppBotService
from app.utils.whatsapp_bot import (
    audio_reply_text,
    catalog_lookup_reply,
    catalog_website_reply,
    greeting_text,
    is_audio_message,
    requests_catalog,
    requests_human,
    with_greeting,
)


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


def test_greeting_identifies_virtual_assistant():
    text = greeting_text("Comfy")
    assert "asistente virtual" in text.lower()
    assert "Comfy" in text
    first = with_greeting("Comfy", "Tenemos queen.", first_reply=True)
    assert first.startswith("¡Hola!")
    assert "Tenemos queen." in first
    later = with_greeting("Comfy", "Tenemos queen.", first_reply=False)
    assert later == "Tenemos queen."


def test_audio_reply_asks_the_customer_to_write():
    assert is_audio_message("audio", "[Audio]") is True
    assert is_audio_message("text", "Hola") is False
    reply = audio_reply_text().lower()
    assert "audio" in reply
    assert "escribir" in reply
    assert "asistente virtual" in reply


def test_human_request_phrases():
    assert requests_human("Necesito un ejecutivo") is True
    assert requests_human("Quiero hablar con una persona") is True
    assert requests_human("Tienen edredón queen?") is False


def test_catalog_lookup_is_professional():
    assert catalog_lookup_reply().startswith("Estoy revisando")


def test_catalog_request_points_to_the_store_website():
    assert requests_catalog("Catalogo") is True
    assert requests_catalog("Muéstrame el catálogo") is True
    assert requests_catalog("Tienen edredón queen?") is False
    reply = catalog_website_reply("https://comfyhonduras.com/")
    assert "https://comfyhonduras.com" in reply
    assert "catálogo" in reply.lower()


def _seed_bot_conversation(db, *, body: str, message_type: str = "text") -> str:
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
            store_url="https://comfyhonduras.com",
        )
    )
    conversation = WhatsAppConversation(
        tenant_id="tenant-a",
        phone="50488887777",
        contact_name="Ana",
    )
    db.add(conversation)
    db.flush()
    db.add(
        WhatsAppMessage(
            tenant_id="tenant-a",
            conversation_id=conversation.id,
            wa_message_id="wamid.1",
            direction="inbound",
            sender="customer",
            body=body,
            message_type=message_type,
            created_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    return conversation.id


def test_bot_asks_to_write_when_customer_sends_audio(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="[Audio]", message_type="audio")
    sent: list[str] = []

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fail_complete(self, messages, tools=None):
        raise AssertionError("DeepSeek should not run for audio")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fail_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert sent
    assert "asistente virtual" in sent[0].lower()
    assert "escribir" in sent[0].lower()


def test_bot_flags_human_request_without_calling_deepseek(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="Necesito un ejecutivo")
    sent: list[str] = []
    flagged: list[str] = []

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fake_flag(self, conv_id, reason):
        flagged.append(reason)

    def fail_complete(self, messages, tools=None):
        raise AssertionError("DeepSeek should not run for a human request")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.flag_handoff",
        fake_flag,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fail_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert flagged == ["human_requested"]
    assert "persona" in sent[0].lower() or "equipo" in sent[0].lower()


def test_bot_sends_website_when_customer_asks_for_catalog(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="Catalogo")
    sent: list[str] = []

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fail_complete(self, messages, tools=None):
        raise AssertionError("DeepSeek should not list the catalog in chat")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fail_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert "https://comfyhonduras.com" in sent[0]


def test_bot_announces_catalog_lookup_before_product_tools(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="Tienen queen?")
    sent: list[str] = []
    calls = {"n": 0}

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fake_complete(self, messages, tools=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "function": {
                            "name": "search_products",
                            "arguments": '{"query": "queen"}',
                        },
                    }
                ],
            }
        return {"content": "Sí, hay queen disponible."}

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fake_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert catalog_lookup_reply() in sent[0]
    assert "asistente virtual" in sent[0].lower()
    assert "queen disponible" in sent[1].lower()
    assert "asistente virtual" not in sent[1].lower()


def test_bot_flags_unknown_when_deepseek_fails(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="Cuál es el horario de la bodega?")
    sent: list[str] = []
    flagged: list[str] = []

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fake_flag(self, conv_id, reason):
        flagged.append(reason)

    def fail_complete(self, messages, tools=None):
        from app.core.exceptions import AppError

        raise AppError("DeepSeek rejected the request (500)", 502)

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.flag_handoff",
        fake_flag,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fail_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert flagged == ["unknown"]
    assert "ayuda" in sent[0].lower() or "persona" in sent[0].lower()


def test_bot_prompt_asks_for_images_and_payment_methods(db):
    conversation_id = _seed_bot_conversation(db, body="Hola")
    prompt = WhatsAppBotService(db, "tenant-a")._system_prompt()
    assert conversation_id
    assert "send_product_images" in prompt
    assert "list_payment_methods" in prompt
    assert "quote_order_total" in prompt
    assert "list_offers" in prompt
    assert "L 1,000" in prompt
    assert "número de cuenta" in prompt


def test_bot_sends_product_images_when_the_customer_asks(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="Me mandas la foto del edredón?")
    db.add(
        CatalogProduct(
            tenant_id="tenant-a",
            sku="COM-1",
            title="Edredon Comfy",
            description="Edredon",
            category="Ropa",
            status="active",
            price=1395,
            stock=4,
            images=["https://cdn.example/comfy.jpg"],
        )
    )
    db.commit()
    sent_text: list[str] = []
    sent_images: list[str] = []
    calls = {"n": 0}

    def fake_reply(self, conv_id, text):
        sent_text.append(text)

    def fake_image(self, conv_id, image_url, caption=""):
        sent_images.append(image_url)

    def fake_complete(self, messages, tools=None):
        calls["n"] += 1
        if calls["n"] == 1:
            tool_names = [tool["function"]["name"] for tool in tools]
            assert "send_product_images" in tool_names
            assert "list_payment_methods" in tool_names
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-img",
                        "function": {
                            "name": "send_product_images",
                            "arguments": '{"sku": "COM-1"}',
                        },
                    }
                ],
            }
        return {"content": "Te envié la foto del edredón."}

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_image_as_bot",
        fake_image,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fake_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert sent_images == ["https://cdn.example/comfy.jpg"]
    assert any("foto del edredón" in text.lower() for text in sent_text)


def test_bot_acknowledges_payment_proof_without_deepseek(db, monkeypatch):
    conversation_id = _seed_bot_conversation(db, body="[Imagen]", message_type="image")
    sent: list[str] = []
    flagged: list[str] = []

    def fake_reply(self, conv_id, text):
        sent.append(text)

    def fake_flag(self, conv_id, reason):
        flagged.append(reason)

    def fail_complete(self, messages, tools=None):
        raise AssertionError("DeepSeek should not run for a payment proof")

    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.reply_as_bot",
        fake_reply,
    )
    monkeypatch.setattr(
        "app.services.whatsapp_service.WhatsAppService.flag_handoff",
        fake_flag,
    )
    monkeypatch.setattr(
        "app.services.deepseek_client.DeepSeekClient.complete",
        fail_complete,
    )

    replied = WhatsAppBotService(db, "tenant-a").reply_to_conversations([conversation_id])

    assert replied == 1
    assert flagged == ["payment_proof"]
    assert "verificado" in sent[0].lower()
    assert "envío" in sent[0].lower() or "envio" in sent[0].lower()
