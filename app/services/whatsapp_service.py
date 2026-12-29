"""WhatsApp Cloud API inbox: webhook ingest, conversation list, and replies."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.models.store_settings import StoreSettings
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.schemas.whatsapp import (
    WhatsAppConversationOut,
    WhatsAppMessageOut,
    WhatsAppThreadOut,
)
from app.services.base import BaseService
from app.utils.whatsapp import (
    digits_only,
    iter_inbound_messages,
    iter_smb_message_echoes,
    verify_meta_signature,
    webhook_phone_number_id,
)

GRAPH_API_VERSION = "v21.0"


def whatsapp_cloud_ready(row: StoreSettings | None) -> bool:
    """True when Cloud API can send and receive for this tenant."""
    if row is None:
        return False
    return bool(
        getattr(row, "whatsapp_cloud_enabled", False)
        and (getattr(row, "whatsapp_phone_number_id", None) or "").strip()
        and (getattr(row, "whatsapp_meta_access_token", None) or "").strip()
        and (getattr(row, "whatsapp_verify_token", None) or "").strip()
    )


def whatsapp_webhook_url(tenant_id: str, public_base: str | None = None) -> str:
    settings = get_settings()
    base = (public_base or settings.api_public_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://") :]
    return f"{base}{settings.api_prefix}/whatsapp/webhook/{tenant_id}"


def request_public_api_base(headers: dict[str, str], fallback_scheme: str = "https") -> str | None:
    """Return a public API origin from proxy headers when API_PUBLIC_URL is local."""
    forwarded_host = (headers.get("x-forwarded-host") or headers.get("host") or "").split(",")[0].strip()
    if not forwarded_host or any(host in forwarded_host for host in ("localhost", "127.0.0.1")):
        return None
    proto = (headers.get("x-forwarded-proto") or fallback_scheme or "https").split(",")[0].strip()
    return f"{proto}://{forwarded_host}"


class WhatsAppRepository:
    """Tenant-scoped persistence for conversations and messages."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def settings_row(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def list_conversations(self) -> list[WhatsAppConversation]:
        return (
            self.db.query(WhatsAppConversation)
            .filter(WhatsAppConversation.tenant_id == self.tenant_id)
            .order_by(WhatsAppConversation.last_message_at.desc())
            .all()
        )

    def get_conversation(self, conversation_id: str) -> WhatsAppConversation | None:
        return (
            self.db.query(WhatsAppConversation)
            .filter(
                WhatsAppConversation.tenant_id == self.tenant_id,
                WhatsAppConversation.id == conversation_id,
            )
            .first()
        )

    def get_by_phone(self, phone: str) -> WhatsAppConversation | None:
        return (
            self.db.query(WhatsAppConversation)
            .filter(
                WhatsAppConversation.tenant_id == self.tenant_id,
                WhatsAppConversation.phone == phone,
            )
            .first()
        )

    def message_exists(self, wa_message_id: str) -> bool:
        if not wa_message_id:
            return False
        return (
            self.db.query(WhatsAppMessage.id)
            .filter(
                WhatsAppMessage.tenant_id == self.tenant_id,
                WhatsAppMessage.wa_message_id == wa_message_id,
            )
            .first()
            is not None
        )

    def message_count(self, conversation_id: str) -> int:
        return (
            self.db.query(WhatsAppMessage)
            .filter(
                WhatsAppMessage.tenant_id == self.tenant_id,
                WhatsAppMessage.conversation_id == conversation_id,
            )
            .count()
        )


class WhatsAppService(BaseService):
    """Inbox use cases for one tenant."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.repo = WhatsAppRepository(db, tenant_id)

    def _require_ready(self) -> StoreSettings:
        row = self.repo.settings_row()
        if not whatsapp_cloud_ready(row):
            raise ConflictError("WhatsApp Cloud API no está activo o faltan credenciales")
        return row  # type: ignore[return-value]

    def _conversation_out(self, row: WhatsAppConversation) -> WhatsAppConversationOut:
        return WhatsAppConversationOut(
            id=row.id,
            phone=row.phone,
            contact_name=row.contact_name or "",
            last_message=row.last_message or "",
            last_message_at=row.last_message_at,
            message_count=self.repo.message_count(row.id),
            needs_human=bool(getattr(row, "needs_human", False)),
            handoff_reason=getattr(row, "handoff_reason", "") or "",
            bot_enabled=self._chat_bot_switch(row),
        )

    def _chat_bot_switch(self, row: WhatsAppConversation) -> bool:
        """Return the per-chat switch shown in the inbox."""
        settings = self.repo.settings_row()
        if settings and getattr(settings, "whatsapp_bot_enabled", False):
            return bool(getattr(row, "bot_enabled", True))
        return bool(getattr(row, "bot_solo_enabled", False))

    def list_conversations(self) -> list[WhatsAppConversationOut]:
        self._require_ready()
        rows = self.repo.list_conversations()
        return [self._conversation_out(row) for row in rows]

    def get_thread(self, conversation_id: str) -> WhatsAppThreadOut:
        self._require_ready()
        row = self.repo.get_conversation(conversation_id)
        if row is None:
            raise NotFoundError("Conversación no encontrada")
        messages = [
            WhatsAppMessageOut.model_validate(item)
            for item in sorted(
                (item for item in row.messages if item.tenant_id == self.tenant_id),
                key=lambda item: item.created_at or datetime.min.replace(tzinfo=timezone.utc),
                reverse=True,
            )
        ]
        return WhatsAppThreadOut(conversation=self._conversation_out(row), messages=messages)

    def delete_conversation(self, conversation_id: str) -> None:
        self._require_ready()
        row = self.repo.get_conversation(conversation_id)
        if row is None:
            raise NotFoundError("Conversación no encontrada")
        self.db.delete(row)
        self.commit()

    def reply(self, conversation_id: str, body: str) -> WhatsAppThreadOut:
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        text = (body or "").strip()
        if not text:
            raise AppError("El mensaje no puede estar vacío")
        wa_id = self._send_text(settings_row, conversation.phone, text)
        now = datetime.now(timezone.utc)
        message = WhatsAppMessage(
            tenant_id=self.tenant_id,
            conversation_id=conversation.id,
            wa_message_id=wa_id,
            direction="outbound",
            sender="staff",
            body=text,
            message_type="text",
            created_at=now,
        )
        conversation.last_message = text
        conversation.last_message_at = now
        conversation.needs_human = False
        conversation.handoff_reason = ""
        self.db.add(message)
        self.commit()
        self.db.refresh(conversation)
        return self.get_thread(conversation.id)

    def set_bot_enabled(self, conversation_id: str, enabled: bool) -> WhatsAppThreadOut:
        """Turn the automatic agent on or off for one conversation."""
        self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        settings = self.repo.settings_row()
        if settings and getattr(settings, "whatsapp_bot_enabled", False):
            conversation.bot_enabled = bool(enabled)
        else:
            conversation.bot_solo_enabled = bool(enabled)
        self.commit()
        return self.get_thread(conversation.id)

    def flag_handoff(self, conversation_id: str, reason: str) -> None:
        """Mark a conversation so the admin inbox shows a human-help alert."""
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        conversation.needs_human = True
        conversation.handoff_reason = (reason or "unknown")[:32]
        self.commit()

    def reply_as_bot(self, conversation_id: str, body: str) -> None:
        """Send an automatic reply and store it as a bot message."""
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        text = (body or "").strip()
        if not text:
            raise AppError("El mensaje no puede estar vacío")
        wa_id = self._send_text(settings_row, conversation.phone, text)
        now = datetime.now(timezone.utc)
        conversation.last_message = text
        conversation.last_message_at = now
        self.db.add(
            WhatsAppMessage(
                tenant_id=self.tenant_id,
                conversation_id=conversation.id,
                wa_message_id=wa_id,
                direction="outbound",
                sender="bot",
                body=text,
                message_type="text",
                created_at=now,
            )
        )
        self.commit()

    def reply_image_as_bot(self, conversation_id: str, image_url: str, caption: str = "") -> None:
        """Send a product image and store it as a bot message."""
        settings_row = self._require_ready()
        conversation = self.repo.get_conversation(conversation_id)
        if conversation is None:
            raise NotFoundError("Conversación no encontrada")
        link = (image_url or "").strip()
        if not link.startswith("https://"):
            raise AppError("La imagen del producto no tiene una URL pública")
        text = (caption or "").strip()[:1024]
        wa_id = self._send_image(settings_row, conversation.phone, link, text)
        now = datetime.now(timezone.utc)
        conversation.last_message = text or "[Imagen]"
        conversation.last_message_at = now
        self.db.add(
            WhatsAppMessage(
                tenant_id=self.tenant_id,
                conversation_id=conversation.id,
                wa_message_id=wa_id,
                direction="outbound",
                sender="bot",
                body=text or "[Imagen]",
                message_type="image",
                media_url=link[:1024],
                created_at=now,
            )
        )
        self.commit()

    def ingest_webhook(self, payload: dict[str, Any]) -> list[str]:
        """Store inbound customer messages. Returns conversation ids that received a new message."""
        row = self.repo.settings_row()
        if row is None or not getattr(row, "whatsapp_cloud_enabled", False):
            return []
        conversation_ids: list[str] = []
        now = datetime.now(timezone.utc)
        for item in iter_inbound_messages(payload):
            if self.repo.message_exists(item["message_id"]):
                continue
            conversation = self.repo.get_by_phone(item["phone"])
            if conversation is None:
                conversation = WhatsAppConversation(
                    tenant_id=self.tenant_id,
                    phone=item["phone"],
                    contact_name=item.get("contact_name") or "",
                )
                self.db.add(conversation)
                self.db.flush()
            elif item.get("contact_name") and not conversation.contact_name:
                conversation.contact_name = item["contact_name"]
            conversation.last_message = item["text"]
            conversation.last_message_at = now
            media_url = self._store_inbound_media(row, item.get("media_id") or "")
            self.db.add(
                WhatsAppMessage(
                    tenant_id=self.tenant_id,
                    conversation_id=conversation.id,
                    wa_message_id=item["message_id"],
                    direction="inbound",
                    sender="customer",
                    body=item["text"],
                    message_type=item.get("message_type") or "text",
                    media_url=media_url,
                    created_at=now,
                )
            )
            if conversation.id not in conversation_ids:
                conversation_ids.append(conversation.id)
        stored_echo = False
        for item in iter_smb_message_echoes(payload):
            if self.repo.message_exists(item["message_id"]):
                continue
            conversation = self.repo.get_by_phone(item["phone"])
            if conversation is None:
                conversation = WhatsAppConversation(
                    tenant_id=self.tenant_id,
                    phone=item["phone"],
                    contact_name="",
                )
                self.db.add(conversation)
                self.db.flush()
            conversation.last_message = item["text"]
            conversation.last_message_at = now
            media_url = self._store_inbound_media(row, item.get("media_id") or "")
            self.db.add(
                WhatsAppMessage(
                    tenant_id=self.tenant_id,
                    conversation_id=conversation.id,
                    wa_message_id=item["message_id"],
                    direction="outbound",
                    sender="staff",
                    body=item["text"],
                    message_type=item.get("message_type") or "text",
                    media_url=media_url,
                    created_at=now,
                )
            )
            stored_echo = True
        if conversation_ids or stored_echo:
            self.commit()
        return conversation_ids

    def _store_inbound_media(self, row: StoreSettings | None, media_id: str) -> str:
        """Download a Cloud API media object and store it as a public file URL."""
        media_id = (media_id or "").strip()
        token = ((row.whatsapp_meta_access_token if row else "") or "").strip()
        if not media_id or not token:
            return ""
        try:
            content = self._download_media(token, media_id)
            from app.services.media_service import MediaService

            return MediaService().save_bytes(content)
        except Exception:
            return ""

    def _download_media(self, token: str, media_id: str) -> bytes:
        headers = {"Authorization": f"Bearer {token}"}
        meta_url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{media_id}"
        with httpx.Client(timeout=30.0) as client:
            meta = client.get(meta_url, headers=headers)
            if meta.status_code >= 400:
                raise AppError("WhatsApp media metadata failed", 502)
            file_url = str((meta.json() or {}).get("url") or "").strip()
            if not file_url:
                raise AppError("WhatsApp media URL missing", 502)
            downloaded = client.get(file_url, headers=headers)
            if downloaded.status_code >= 400 or not downloaded.content:
                raise AppError("WhatsApp media download failed", 502)
            return downloaded.content

    def _send_text(self, row: StoreSettings, phone: str, body: str) -> str:
        digits = digits_only(phone)
        if not digits:
            raise AppError("Teléfono inválido")
        phone_id = (row.whatsapp_phone_number_id or "").strip()
        token = (row.whatsapp_meta_access_token or "").strip()
        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": digits,
            "type": "text",
            "text": {"preview_url": False, "body": body[:4000]},
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise AppError("No se pudo conectar con WhatsApp Cloud API", 502) from exc
        if response.status_code >= 400:
            raise AppError(
                f"WhatsApp rechazó el envío ({response.status_code})",
                502,
            )
        data = response.json() if response.content else {}
        messages = data.get("messages") or []
        if messages and isinstance(messages[0], dict):
            wa_id = str(messages[0].get("id") or "").strip()
            if wa_id:
                return wa_id
        return f"local-{uuid.uuid4()}"

    def _send_image(self, row: StoreSettings, phone: str, image_url: str, caption: str) -> str:
        digits = digits_only(phone)
        if not digits:
            raise AppError("Teléfono inválido")
        phone_id = (row.whatsapp_phone_number_id or "").strip()
        token = (row.whatsapp_meta_access_token or "").strip()
        url = f"https://graph.facebook.com/{GRAPH_API_VERSION}/{phone_id}/messages"
        image: dict[str, str] = {"link": image_url}
        if caption:
            image["caption"] = caption
        payload = {
            "messaging_product": "whatsapp",
            "to": digits,
            "type": "image",
            "image": image,
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise AppError("No se pudo conectar con WhatsApp Cloud API", 502) from exc
        if response.status_code >= 400:
            raise AppError(
                f"WhatsApp rechazó el envío de la imagen ({response.status_code})",
                502,
            )
        data = response.json() if response.content else {}
        messages = data.get("messages") or []
        if messages and isinstance(messages[0], dict):
            wa_id = str(messages[0].get("id") or "").strip()
            if wa_id:
                return wa_id
        return f"local-{uuid.uuid4()}"


class WhatsAppWebhookService(BaseService):
    """Public webhook verification and tenant routing."""

    def settings_by_tenant(self, tenant_id: str) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant_id)
            .first()
        )

    def settings_by_verify_token(self, token: str) -> StoreSettings | None:
        expected = (token or "").strip()
        if not expected:
            return None
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.whatsapp_verify_token == expected)
            .first()
        )

    def settings_by_phone_number_id(self, phone_number_id: str) -> StoreSettings | None:
        phone_id = (phone_number_id or "").strip()
        if not phone_id:
            return None
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.whatsapp_phone_number_id == phone_id)
            .first()
        )

    def verify(self, tenant_id: str | None, mode: str, token: str, challenge: str) -> str:
        if mode != "subscribe" or not token or challenge is None:
            raise AppError("Webhook verification failed", 403)
        row = (
            self.settings_by_tenant(tenant_id)
            if tenant_id
            else self.settings_by_verify_token(token)
        )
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
        row = self.settings_by_tenant(tenant_id) if tenant_id else None
        if row is None:
            row = self.settings_by_phone_number_id(webhook_phone_number_id(payload))
        if row is None:
            from app.services.social_inbox_service import SocialWebhookService
            from app.utils.social_messaging import is_social_webhook

            if is_social_webhook(payload):
                row = SocialWebhookService(self.db).settings_by_account(payload)
        if row is None:
            return "", []
        secret = (getattr(row, "whatsapp_app_secret", None) or "").strip()
        if not verify_meta_signature(secret, raw_body, signature):
            raise AppError("Invalid webhook signature", 403)
        from app.utils.social_messaging import is_social_webhook

        if is_social_webhook(payload):
            from app.services.social_inbox_service import SocialWebhookService

            return SocialWebhookService(self.db).ingest(
                payload,
                tenant_id=row.tenant_id,
                raw_body=raw_body,
                signature=signature,
            )
        conversation_ids = WhatsAppService(self.db, row.tenant_id).ingest_webhook(payload)
        return row.tenant_id, conversation_ids
