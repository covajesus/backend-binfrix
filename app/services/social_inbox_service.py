"""Facebook and Instagram inbox: webhook ingest, conversation list, and replies."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.social import SocialConversation, SocialMessage
from app.models.store_settings import StoreSettings
from app.schemas.social import SocialConversationOut, SocialMessageOut, SocialThreadOut
from app.services.base import BaseService
from app.utils.social_messaging import (
    SOCIAL_CHANNELS,
    is_social_webhook,
    iter_inbound_social_comments,
    iter_inbound_social_messages,
    social_channel_from_payload,
    webhook_social_account_id,
)
from app.utils.whatsapp import verify_meta_signature

GRAPH_API_VERSION = "v21.0"


def social_page_token(row: StoreSettings | None) -> str:
    """Return the Page token, falling back to the WhatsApp Meta token."""
    if row is None:
        return ""
    page_token = (getattr(row, "facebook_page_access_token", None) or "").strip()
    if page_token:
        return page_token
    return (getattr(row, "whatsapp_meta_access_token", None) or "").strip()


def social_channel_enabled(row: StoreSettings | None, channel: str) -> bool:
    if row is None or channel not in SOCIAL_CHANNELS:
        return False
    if channel == "facebook":
        return bool(getattr(row, "facebook_messenger_enabled", False))
    return bool(getattr(row, "instagram_messaging_enabled", False))


def social_inbox_ready(row: StoreSettings | None, channel: str) -> bool:
    """True when this channel can send and receive messages."""
    if not social_channel_enabled(row, channel):
        return False
    token = social_page_token(row)
    verify = (getattr(row, "whatsapp_verify_token", None) or "").strip()
    page_id = (getattr(row, "facebook_page_id", None) or "").strip()
    if channel == "facebook":
        return bool(token and verify and page_id)
    instagram_id = (getattr(row, "instagram_account_id", None) or "").strip()
    return bool(token and verify and instagram_id)


def social_bot_enabled(row: StoreSettings | None, channel: str) -> bool:
    if row is None:
        return False
    if channel == "facebook":
        return bool(getattr(row, "facebook_bot_enabled", False))
    return bool(getattr(row, "instagram_bot_enabled", False))


def social_bot_ready(row: StoreSettings | None, channel: str) -> bool:
    """True when this channel has messaging credentials and a DeepSeek key."""
    if row is None:
        return False
    return bool((getattr(row, "deepseek_api_key", None) or "").strip() and social_inbox_ready(row, channel))


def social_conversation_bot_allowed(row: StoreSettings | None, conversation) -> bool:
    """True when this social chat should receive an automatic reply."""
    if conversation is None:
        return False
    channel = str(getattr(conversation, "channel", "") or "")
    if not social_bot_ready(row, channel):
        return False
    if social_bot_enabled(row, channel):
        return bool(getattr(conversation, "bot_enabled", True))
    return bool(getattr(conversation, "bot_solo_enabled", False))


def social_webhook_url(tenant_id: str, public_base: str | None = None) -> str:
    settings = get_settings()
    base = (public_base or settings.api_public_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://") :]
    return f"{base}{settings.api_prefix}/social/webhook/{tenant_id}"


class SocialRepository:
    """Tenant-scoped persistence for social conversations and messages."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def settings_row(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def list_conversations(self, channel: str, thread_type: str = "message") -> list[SocialConversation]:
        return (
            self.db.query(SocialConversation)
            .filter(
                SocialConversation.tenant_id == self.tenant_id,
                SocialConversation.channel == channel,
                SocialConversation.thread_type == thread_type,
            )
            .order_by(SocialConversation.last_message_at.desc())
            .all()
        )

    def get_conversation(self, conversation_id: str, channel: str | None = None) -> SocialConversation | None:
        query = self.db.query(SocialConversation).filter(
            SocialConversation.tenant_id == self.tenant_id,
            SocialConversation.id == conversation_id,
        )
        if channel:
            query = query.filter(SocialConversation.channel == channel)
        return query.first()

    def get_thread(
        self,
        channel: str,
        thread_type: str,
        external_user_id: str,
        post_id: str,
    ) -> SocialConversation | None:
        return (
            self.db.query(SocialConversation)
            .filter(
                SocialConversation.tenant_id == self.tenant_id,
                SocialConversation.channel == channel,
                SocialConversation.thread_type == thread_type,
                SocialConversation.external_user_id == external_user_id,
                SocialConversation.post_id == post_id,
            )
            .first()
        )

    def message_exists(self, external_message_id: str) -> bool:
        if not external_message_id:
            return False
        return (
            self.db.query(SocialMessage.id)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.external_message_id == external_message_id,
            )
            .first()
            is not None
        )

    def message_count(self, conversation_id: str) -> int:
        return (
            self.db.query(SocialMessage)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.conversation_id == conversation_id,
            )
            .count()
        )


class SocialInboxService(BaseService):
    """Inbox use cases for one tenant and one social channel."""

    def __init__(self, db: Session, tenant_id: str, channel: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.channel = channel
        self.repo = SocialRepository(db, tenant_id)

    def _require_ready(self) -> StoreSettings:
        row = self.repo.settings_row()
        if not social_inbox_ready(row, self.channel):
            raise ConflictError("Este canal no está activo o faltan credenciales de Meta")
        return row  # type: ignore[return-value]

    def _conversation_out(self, row: SocialConversation) -> SocialConversationOut:
        return SocialConversationOut(
            id=row.id,
            channel=row.channel,
            thread_type=row.thread_type or "message",
            external_user_id=row.external_user_id or "",
            post_id=row.post_id or "",
            contact_name=row.contact_name or "",
            last_message=row.last_message or "",
            last_message_at=row.last_message_at,
            message_count=self.repo.message_count(row.id),
            needs_human=bool(getattr(row, "needs_human", False)),
            handoff_reason=getattr(row, "handoff_reason", "") or "",
            bot_enabled=self._chat_bot_switch(row),
        )

    def _chat_bot_switch(self, row: SocialConversation) -> bool:
        settings = self.repo.settings_row()
        if social_bot_enabled(settings, self.channel):
            return bool(getattr(row, "bot_enabled", True))
        return bool(getattr(row, "bot_solo_enabled", False))

    def list_conversations(self) -> list[SocialConversationOut]:
        self._require_ready()
        return [self._conversation_out(row) for row in self.repo.list_conversations(self.channel)]

    def get_thread(self, conversation_id: str) -> SocialThreadOut:
        self._require_ready()
        row = self.repo.get_conversation(conversation_id, self.channel)
        if row is None:
            raise NotFoundError("Conversación no encontrada")
        messages = [
            SocialMessageOut.model_validate(item)
            for item in row.messages
            if item.tenant_id == self.tenant_id
        ]
        return SocialThreadOut(conversation=self._conversation_out(row), messages=messages)

    def delete_conversation(self, conversation_id: str) -> None:
        self._require_ready()
        row = self.repo.get_conversation(conversation_id, self.channel)
        if row is None:
            raise NotFoundError("Conversación no encontrada")
        self.db.delete(row)
        self.commit()

    def reply(self, conversation_id: str, body: str) -> SocialThreadOut:
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id, self.channel)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        text = (body or "").strip()
        if not text:
            raise AppError("El mensaje no puede estar vacío")
        external_id = self._send_outbound(settings_row, conversation, text)
        now = datetime.now(timezone.utc)
        conversation.last_message = text
        conversation.last_message_at = now
        conversation.needs_human = False
        conversation.handoff_reason = ""
        self.db.add(
            SocialMessage(
                tenant_id=self.tenant_id,
                conversation_id=conversation.id,
                external_message_id=external_id,
                direction="outbound",
                sender="staff",
                body=text,
                message_type="text",
                created_at=now,
            )
        )
        self.commit()
        self.db.refresh(conversation)
        return self.get_thread(conversation.id)

    def set_bot_enabled(self, conversation_id: str, enabled: bool) -> SocialThreadOut:
        self._require_ready()
        conversation = self.repo.get_conversation(conversation_id, self.channel)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        settings = self.repo.settings_row()
        if social_bot_enabled(settings, self.channel):
            conversation.bot_enabled = bool(enabled)
        else:
            conversation.bot_solo_enabled = bool(enabled)
        self.commit()
        return self.get_thread(conversation.id)

    def flag_handoff(self, conversation_id: str, reason: str) -> None:
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        conversation.needs_human = True
        conversation.handoff_reason = (reason or "unknown")[:32]
        self.commit()

    def reply_as_bot(self, conversation_id: str, body: str) -> None:
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        text = (body or "").strip()
        if not text:
            raise AppError("El mensaje no puede estar vacío")
        external_id = self._send_outbound(settings_row, conversation, text)
        now = datetime.now(timezone.utc)
        conversation.last_message = text
        conversation.last_message_at = now
        self.db.add(
            SocialMessage(
                tenant_id=self.tenant_id,
                conversation_id=conversation.id,
                external_message_id=external_id,
                direction="outbound",
                sender="bot",
                body=text,
                message_type="text",
                created_at=now,
            )
        )
        self.commit()

    def reply_image_as_bot(self, conversation_id: str, image_url: str, caption: str = "") -> None:
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        link = (image_url or "").strip()
        if not link.startswith("https://"):
            raise AppError("La imagen del producto no tiene una URL pública")
        text = (caption or "").strip()[:1024]
        if conversation.thread_type == "comment":
            self.reply_as_bot(conversation_id, text or link)
            return
        external_id = self._send_image(settings_row, conversation.external_user_id, link)
        if text:
            self._send_text(settings_row, conversation.external_user_id, text)
        now = datetime.now(timezone.utc)
        conversation.last_message = text or "[Imagen]"
        conversation.last_message_at = now
        self.db.add(
            SocialMessage(
                tenant_id=self.tenant_id,
                conversation_id=conversation.id,
                external_message_id=external_id,
                direction="outbound",
                sender="bot",
                body=text or "[Imagen]",
                message_type="image",
                media_url=link[:1024],
                created_at=now,
            )
        )
        self.commit()

    def ingest_events(self, events: list[dict[str, str]]) -> list[str]:
        """Store inbound DMs or comments. Returns conversation ids that received a new message."""
        row = self.repo.settings_row()
        conversation_ids: list[str] = []
        now = datetime.now(timezone.utc)
        for item in events:
            if item.get("channel") != self.channel:
                continue
            thread_type = item.get("thread_type") or "message"
            if thread_type == "message" and not social_channel_enabled(row, self.channel):
                continue
            if thread_type == "comment" and not social_page_token(row):
                continue
            if self.repo.message_exists(item["message_id"]):
                continue
            conversation = self.repo.get_thread(
                self.channel,
                item.get("thread_type") or "message",
                item["external_user_id"],
                item.get("post_id") or "",
            )
            if conversation is None:
                conversation = SocialConversation(
                    tenant_id=self.tenant_id,
                    channel=self.channel,
                    thread_type=item.get("thread_type") or "message",
                    external_user_id=item["external_user_id"],
                    post_id=item.get("post_id") or "",
                    contact_name=item.get("contact_name") or "",
                )
                self.db.add(conversation)
                self.db.flush()
            elif item.get("contact_name") and not conversation.contact_name:
                conversation.contact_name = item["contact_name"]
            conversation.last_message = item["text"]
            conversation.last_message_at = now
            self.db.add(
                SocialMessage(
                    tenant_id=self.tenant_id,
                    conversation_id=conversation.id,
                    external_message_id=item["message_id"],
                    direction="inbound",
                    sender="customer",
                    body=item["text"],
                    message_type=item.get("message_type") or "text",
                    media_url=(item.get("media_url") or "")[:1024],
                    created_at=now,
                )
            )
            if conversation.id not in conversation_ids:
                conversation_ids.append(conversation.id)
        if conversation_ids:
            self.commit()
        return conversation_ids

    def _send_outbound(self, row: StoreSettings, conversation: SocialConversation, text: str) -> str:
        if conversation.thread_type == "comment":
            return self._reply_comment(row, conversation, text)
        return self._send_text(row, conversation.external_user_id, text)

    def _graph_post(self, token: str, path: str, payload: dict[str, Any], error_label: str) -> dict[str, Any]:
        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{path.lstrip('/')}"
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise AppError(f"No se pudo conectar con Meta ({error_label})", 502) from exc
        if response.status_code >= 400:
            raise AppError(f"Meta rechazó el envío ({response.status_code})", 502)
        return response.json() if response.content else {}

    def _send_text(self, row: StoreSettings, recipient_id: str, body: str) -> str:
        token = social_page_token(row)
        data = self._graph_post(
            token,
            "me/messages",
            {
                "recipient": {"id": recipient_id},
                "messaging_type": "RESPONSE",
                "message": {"text": body[:2000]},
            },
            self.channel,
        )
        message_id = str(data.get("message_id") or "").strip()
        return message_id or f"local-{uuid.uuid4()}"

    def _send_image(self, row: StoreSettings, recipient_id: str, image_url: str) -> str:
        token = social_page_token(row)
        data = self._graph_post(
            token,
            "me/messages",
            {
                "recipient": {"id": recipient_id},
                "messaging_type": "RESPONSE",
                "message": {
                    "attachment": {
                        "type": "image",
                        "payload": {"url": image_url, "is_reusable": True},
                    }
                },
            },
            self.channel,
        )
        message_id = str(data.get("message_id") or "").strip()
        return message_id or f"local-{uuid.uuid4()}"

    def _reply_comment(self, row: StoreSettings, conversation: SocialConversation, text: str) -> str:
        token = social_page_token(row)
        latest = (
            self.db.query(SocialMessage)
            .filter(
                SocialMessage.tenant_id == self.tenant_id,
                SocialMessage.conversation_id == conversation.id,
                SocialMessage.direction == "inbound",
            )
            .order_by(SocialMessage.created_at.desc())
            .first()
        )
        comment_id = (latest.external_message_id if latest else "") or ""
        if not comment_id:
            raise AppError("No hay un comentario al que responder")
        path = f"{comment_id}/replies" if self.channel == "instagram" else f"{comment_id}/comments"
        data = self._graph_post(token, path, {"message": text[:2000]}, self.channel)
        reply_id = str(data.get("id") or "").strip()
        return reply_id or f"local-{uuid.uuid4()}"


class SocialWebhookService(BaseService):
    """Public webhook verification and tenant routing for Facebook and Instagram."""

    def settings_by_tenant(self, tenant_id: str) -> StoreSettings | None:
        return self.db.query(StoreSettings).filter(StoreSettings.tenant_id == tenant_id).first()

    def settings_by_verify_token(self, token: str) -> StoreSettings | None:
        expected = (token or "").strip()
        if not expected:
            return None
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.whatsapp_verify_token == expected)
            .first()
        )

    def settings_by_account(self, payload: dict[str, Any]) -> StoreSettings | None:
        account_id = webhook_social_account_id(payload)
        channel = social_channel_from_payload(payload)
        if not account_id or not channel:
            return None
        if channel == "facebook":
            return (
                self.db.query(StoreSettings)
                .filter(StoreSettings.facebook_page_id == account_id)
                .first()
            )
        row = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.instagram_account_id == account_id)
            .first()
        )
        if row is not None:
            return row
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.facebook_page_id == account_id)
            .first()
        )

    def verify(self, tenant_id: str | None, mode: str, token: str, challenge: str) -> str:
        if mode != "subscribe" or not token or challenge is None:
            raise AppError("Webhook verification failed", 403)
        row = self.settings_by_tenant(tenant_id) if tenant_id else self.settings_by_verify_token(token)
        expected = (getattr(row, "whatsapp_verify_token", None) or "").strip() if row else ""
        if not row or not expected or token != expected:
            raise AppError("Webhook verification failed", 403)
        return str(challenge)

    def ingest(
        self,
        payload: dict[str, Any],
        *,
        tenant_id: str | None,
        raw_body: bytes,
        signature: str,
    ) -> tuple[str, list[str]]:
        if not is_social_webhook(payload):
            return "", []
        row = self.settings_by_tenant(tenant_id) if tenant_id else None
        if row is None:
            row = self.settings_by_account(payload)
        if row is None:
            return "", []
        secret = (getattr(row, "whatsapp_app_secret", None) or "").strip()
        if not verify_meta_signature(secret, raw_body, signature):
            raise AppError("Invalid webhook signature", 403)
        channel = social_channel_from_payload(payload)
        events = [*iter_inbound_social_messages(payload), *iter_inbound_social_comments(payload)]
        conversation_ids = SocialInboxService(self.db, row.tenant_id, channel).ingest_events(events)
        return row.tenant_id, conversation_ids
