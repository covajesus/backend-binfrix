"""Facebook and Instagram auto-reply using the tenant DeepSeek key and store tools."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.models.social import SocialConversation, SocialMessage
from app.models.store_settings import StoreSettings
from app.services.social_inbox_service import (
    SocialInboxService,
    social_bot_ready,
    social_conversation_bot_allowed,
)
from app.services.whatsapp_bot_config_service import WhatsAppBotConfigService
from app.services.whatsapp_bot_service import WhatsAppBotService

logger = logging.getLogger("binfrix")


class SocialBotService(WhatsAppBotService):
    """Replies to inbound Facebook or Instagram messages and comments."""

    def __init__(self, db: Session, tenant_id: str, channel: str):
        super().__init__(db, tenant_id)
        self.channel = channel
        self.config = WhatsAppBotConfigService(db, tenant_id, channel=channel)
        self.inbox = SocialInboxService(db, tenant_id, channel)

    def _bot_ready(self, row: StoreSettings | None) -> bool:
        return social_bot_ready(row, self.channel)

    def _conversation_allowed(self, row: StoreSettings | None, conversation) -> bool:
        return social_conversation_bot_allowed(row, conversation)

    def _load_conversation(self, conversation_id: str):
        return (
            self.db.query(SocialConversation)
            .filter(
                SocialConversation.tenant_id == self.tenant_id,
                SocialConversation.channel == self.channel,
                SocialConversation.id == conversation_id,
            )
            .first()
        )

    def _history(self, conversation_id: str) -> list[dict[str, str]]:
        rows = (
            self.db.query(SocialMessage)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.conversation_id == conversation_id,
            )
            .order_by(SocialMessage.created_at.desc())
            .limit(12)
            .all()
        )
        history: list[dict[str, str]] = []
        for item in reversed(rows):
            body = (item.body or "").strip()
            if not body:
                continue
            role = "user" if item.direction == "inbound" else "assistant"
            history.append({"role": role, "content": body[:2000]})
        return history

    def _latest_inbound(self, conversation_id: str) -> SocialMessage | None:
        return (
            self.db.query(SocialMessage)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.conversation_id == conversation_id,
                SocialMessage.direction == "inbound",
            )
            .order_by(SocialMessage.created_at.desc())
            .first()
        )

    def _has_bot_reply(self, conversation_id: str) -> bool:
        return (
            self.db.query(SocialMessage.id)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.conversation_id == conversation_id,
                SocialMessage.sender == "bot",
            )
            .first()
            is not None
        )


def run_social_bot_replies(tenant_id: str, conversation_ids: list[str]) -> None:
    """Background entry point. Opens its own database session."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        if not conversation_ids:
            return
        first = (
            db.query(SocialConversation)
            .filter(
                SocialConversation.tenant_id == tenant_id,
                SocialConversation.id == conversation_ids[0],
            )
            .first()
        )
        if first is None:
            return
        SocialBotService(db, tenant_id, first.channel).reply_to_conversations(conversation_ids)
    except Exception:
        logger.exception("Social bot background task failed tenant=%s", tenant_id)
    finally:
        db.close()
