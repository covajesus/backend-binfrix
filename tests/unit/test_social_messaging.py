"""Facebook and Instagram webhook helpers and inbox ingest."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.social import SocialConversation, SocialMessage
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.social_inbox_service import SocialInboxService
from app.services.whatsapp_service import WhatsAppService
from app.models.whatsapp import WhatsAppConversation
from app.utils.social_messaging import (
    iter_inbound_social_comments,
    iter_inbound_social_messages,
    social_channel_from_payload,
)


MESSENGER_WEBHOOK = {
    "object": "page",
    "entry": [
        {
            "id": "111",
            "messaging": [
                {
                    "sender": {"id": "psid-1"},
                    "recipient": {"id": "111"},
                    "message": {"mid": "mid.1", "text": "Hola, tienen queen?"},
                }
            ],
        }
    ],
}

INSTAGRAM_COMMENT_WEBHOOK = {
    "object": "instagram",
    "entry": [
        {
            "id": "1784",
            "changes": [
                {
                    "field": "comments",
                    "value": {
                        "id": "comment-1",
                        "text": "Precio?",
                        "from": {"id": "ig-user", "username": "ana"},
                        "media": {"id": "media-9"},
                    },
                }
            ],
        }
    ],
}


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


def test_messenger_payload_extracts_inbound_text():
    assert social_channel_from_payload(MESSENGER_WEBHOOK) == "facebook"
    rows = iter_inbound_social_messages(MESSENGER_WEBHOOK)
    assert len(rows) == 1
    assert rows[0]["external_user_id"] == "psid-1"
    assert rows[0]["text"] == "Hola, tienen queen?"


def test_instagram_comment_payload_extracts_post_and_author():
    rows = iter_inbound_social_comments(INSTAGRAM_COMMENT_WEBHOOK)
    assert len(rows) == 1
    assert rows[0]["channel"] == "instagram"
    assert rows[0]["post_id"] == "media-9"
    assert rows[0]["contact_name"] == "ana"


def _seed_social(db):
    db.add(Tenant(id="tenant-a", name="Comfy", slug="comfy"))
    db.flush()
    db.add(
        StoreSettings(
            tenant_id="tenant-a",
            facebook_messenger_enabled=True,
            facebook_page_id="111",
            facebook_page_access_token="page-token",
            whatsapp_verify_token="verify",
            whatsapp_cloud_enabled=True,
            whatsapp_phone_number_id="104",
            whatsapp_meta_access_token="meta",
        )
    )
    db.commit()


def test_social_inbox_lists_newest_conversation_first(db):
    _seed_social(db)
    older = SocialConversation(
        tenant_id="tenant-a",
        channel="facebook",
        thread_type="message",
        external_user_id="old",
        contact_name="Viejo",
        last_message_at=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    newer = SocialConversation(
        tenant_id="tenant-a",
        channel="facebook",
        thread_type="message",
        external_user_id="new",
        contact_name="Nuevo",
        last_message_at=datetime.now(timezone.utc),
    )
    db.add_all([older, newer])
    db.commit()
    rows = SocialInboxService(db, "tenant-a", "facebook").list_conversations()
    assert [row.contact_name for row in rows] == ["Nuevo", "Viejo"]


def test_social_thread_lists_newest_message_first(db):
    _seed_social(db)
    conversation = SocialConversation(
        tenant_id="tenant-a",
        channel="facebook",
        thread_type="message",
        external_user_id="psid-1",
    )
    db.add(conversation)
    db.flush()
    now = datetime.now(timezone.utc)
    db.add_all(
        [
            SocialMessage(
                tenant_id="tenant-a",
                conversation_id=conversation.id,
                external_message_id="m1",
                body="primero",
                created_at=now - timedelta(minutes=5),
            ),
            SocialMessage(
                tenant_id="tenant-a",
                conversation_id=conversation.id,
                external_message_id="m2",
                body="segundo",
                created_at=now,
            ),
        ]
    )
    db.commit()
    thread = SocialInboxService(db, "tenant-a", "facebook").get_thread(conversation.id)
    assert [item.body for item in thread.messages] == ["segundo", "primero"]


def test_whatsapp_list_keeps_newest_even_without_handoff(db):
    _seed_social(db)
    db.add(
        WhatsAppConversation(
            tenant_id="tenant-a",
            phone="504111",
            contact_name="Handoff",
            needs_human=True,
            last_message_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
    )
    db.add(
        WhatsAppConversation(
            tenant_id="tenant-a",
            phone="504222",
            contact_name="Reciente",
            needs_human=False,
            last_message_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    rows = WhatsAppService(db, "tenant-a").list_conversations()
    assert [row.contact_name for row in rows] == ["Reciente", "Handoff"]
