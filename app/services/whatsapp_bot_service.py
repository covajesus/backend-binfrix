"""WhatsApp auto-reply with the tenant DeepSeek key and tenant product tools."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.models.whatsapp import WhatsAppConversation, WhatsAppMessage
from app.services.base import BaseService
from app.services.deepseek_client import DeepSeekClient
from app.services.deepseek_expense_service import DeepSeekExpenseService
from app.services.product_catalog_mcp_service import (
    conversation_bot_allowed,
    whatsapp_bot_ready,
)
from app.services.store_mcp_service import StoreMcpService
from app.services.whatsapp_bot_config_service import WhatsAppBotConfigService
from app.services.whatsapp_service import WhatsAppService
from app.utils.whatsapp_bot import (
    CATALOG_TOOL_NAMES,
    SALES_FLOW_INSTRUCTIONS,
    audio_reply_text,
    catalog_lookup_reply,
    catalog_website_reply,
    human_request_reply,
    is_audio_message,
    is_payment_proof_message,
    payment_proof_reply,
    payment_unavailable_reply,
    requests_catalog,
    requests_human,
    unknown_reply,
    with_greeting,
)

logger = logging.getLogger("binfrix")

HISTORY_LIMIT = 12
MAX_TOOL_ROUNDS = 6
MAX_IMAGES_PER_REPLY = 3
FALLBACK_REPLY = unknown_reply()
HANDOFF_UNKNOWN = "unknown"
HANDOFF_HUMAN = "human_requested"
HANDOFF_PAYMENT = "payment_proof"
HANDOFF_PAYMENT_UNAVAILABLE = "payment_unavailable"

FAQ_SEARCH_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_faqs",
        "description": "Search this store frequently asked questions and answers.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Customer question or keywords.",
                }
            },
            "required": ["query"],
        },
    },
}

SEND_PRODUCT_IMAGES_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "send_product_images",
        "description": (
            "Send this store product photos to the customer on WhatsApp. "
            "Call it when the customer asks to see a product."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "Product id."},
                "sku": {"type": "string", "description": "Product SKU."},
                "color": {"type": "string", "description": "Optional color to prefer."},
            },
        },
    },
}

HUMAN_ASSISTANCE_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "request_human_assistance",
        "description": (
            "Call this when the customer asks for a person or executive, "
            "or when the catalog tools cannot answer the question."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {
                    "type": "string",
                    "enum": [HANDOFF_UNKNOWN, HANDOFF_HUMAN, HANDOFF_PAYMENT_UNAVAILABLE],
                    "description": (
                        "unknown if the answer is not available; "
                        "human_requested if the customer asked for a person; "
                        "payment_unavailable if checkout cannot be completed in chat."
                    ),
                }
            },
            "required": ["reason"],
        },
    },
}


class WhatsAppBotService(BaseService):
    """Replies to inbound WhatsApp messages for one tenant."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.store_tools = StoreMcpService(db, tenant_id)
        self.catalog = self.store_tools.catalog
        self.config = WhatsAppBotConfigService(db, tenant_id)
        self.inbox = WhatsAppService(db, tenant_id)
        self._pending_handoff = ""
        self._catalog_notice_sent = False
        self._first_reply = False

    def reply_to_conversations(self, conversation_ids: list[str]) -> int:
        from app.services.license_account_service import LicenseAccountService

        account = LicenseAccountService(self.db)
        if account.store_is_closed(self.tenant_id):
            return self._reply_store_closed(conversation_ids, account.closed_chat_message(self.tenant_id))
        row = self._settings()
        if not self._bot_ready(row):
            return 0
        replied = 0
        for conversation_id in conversation_ids:
            try:
                if self._reply_one(row, conversation_id):
                    replied += 1
            except Exception:
                logger.exception(
                    "WhatsApp bot failed tenant=%s conversation=%s",
                    self.tenant_id,
                    conversation_id,
                )
                self.db.rollback()
        return replied

    def _reply_store_closed(self, conversation_ids: list[str], text: str) -> int:
        """Tell inbound chats the store is closed. Comments stay unanswered."""
        replied = 0
        for conversation_id in conversation_ids:
            try:
                conversation = self._load_conversation(conversation_id)
                if conversation is None:
                    continue
                if getattr(conversation, "thread_type", "message") == "comment":
                    continue
                history = self._history(conversation.id)
                if not history or history[-1]["role"] != "user":
                    continue
                self.inbox.reply_as_bot(conversation.id, text)
                replied += 1
            except Exception:
                logger.exception(
                    "Closed-store reply failed tenant=%s conversation=%s",
                    self.tenant_id,
                    conversation_id,
                )
                self.db.rollback()
        return replied

    def _bot_ready(self, row: StoreSettings | None) -> bool:
        return whatsapp_bot_ready(row)

    def _conversation_allowed(self, row: StoreSettings | None, conversation) -> bool:
        return conversation_bot_allowed(row, conversation)

    def _load_conversation(self, conversation_id: str):
        return (
            self.db.query(WhatsAppConversation)
            .filter(
                WhatsAppConversation.tenant_id == self.tenant_id,
                WhatsAppConversation.id == conversation_id,
            )
            .first()
        )

    def _reply_one(self, row: StoreSettings, conversation_id: str) -> bool:
        conversation = self._load_conversation(conversation_id)
        if conversation is None:
            return False
        if not self._conversation_allowed(row, conversation):
            return False
        inbound = self._latest_inbound(conversation.id)
        if inbound is None:
            return False
        history = self._history(conversation.id)
        if not history or history[-1]["role"] != "user":
            return False

        self._pending_handoff = ""
        self._catalog_notice_sent = False
        store_name = self._store_name()
        first_reply = not self._has_bot_reply(conversation.id)
        self._first_reply = first_reply
        inbound_text = (inbound.body or "").strip()

        if is_audio_message(inbound.message_type, inbound_text):
            text = with_greeting(store_name, audio_reply_text(), first_reply=first_reply)
            self.inbox.reply_as_bot(conversation.id, text)
            return True

        if is_payment_proof_message(inbound.message_type, inbound_text):
            self.inbox.flag_handoff(conversation.id, HANDOFF_PAYMENT)
            text = with_greeting(store_name, payment_proof_reply(), first_reply=first_reply)
            self.inbox.reply_as_bot(conversation.id, text)
            return True

        if requests_human(inbound_text):
            self.inbox.flag_handoff(conversation.id, HANDOFF_HUMAN)
            text = with_greeting(store_name, human_request_reply(), first_reply=first_reply)
            self.inbox.reply_as_bot(conversation.id, text)
            return True

        if requests_catalog(inbound_text):
            text = with_greeting(
                store_name,
                catalog_website_reply(getattr(row, "store_url", "") or ""),
                first_reply=first_reply,
            )
            self.inbox.reply_as_bot(conversation.id, text)
            return True

        text, handoff = self._compose_reply(row, conversation.id, history)
        if handoff:
            self.inbox.flag_handoff(conversation.id, handoff)
        if not text:
            text = unknown_reply()
            if not handoff:
                self.inbox.flag_handoff(conversation.id, HANDOFF_UNKNOWN)
        text = with_greeting(store_name, text, first_reply=self._first_reply)
        self.inbox.reply_as_bot(conversation.id, text)
        return True

    def _compose_reply(
        self,
        row: StoreSettings,
        conversation_id: str,
        history: list[dict[str, str]],
    ) -> tuple[str, str]:
        client = DeepSeekClient(row.deepseek_api_key or "")
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt()},
            *history,
        ]
        tools = [
            *self.store_tools.deepseek_tools(),
            SEND_PRODUCT_IMAGES_TOOL,
            FAQ_SEARCH_TOOL,
            HUMAN_ASSISTANCE_TOOL,
        ]
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                message = client.complete(messages, tools)
                self._record_usage(client)
                tool_calls = message.get("tool_calls") or []
                if tool_calls:
                    messages.append(
                        {
                            "role": "assistant",
                            "content": message.get("content") or "",
                            "tool_calls": tool_calls,
                        }
                    )
                    for call in tool_calls:
                        messages.append(self._tool_result(conversation_id, call))
                    continue
                text = str(message.get("content") or "").strip()
                handoff = self._pending_handoff
                if not text:
                    return unknown_reply(), handoff or HANDOFF_UNKNOWN
                if text == FALLBACK_REPLY and not handoff:
                    handoff = HANDOFF_UNKNOWN
                return text[:4000], handoff
        except AppError:
            logger.exception("DeepSeek reply failed tenant=%s", self.tenant_id)
            return unknown_reply(), HANDOFF_UNKNOWN
        return unknown_reply(), self._pending_handoff or HANDOFF_UNKNOWN

    def _record_usage(self, client: DeepSeekClient) -> None:
        """Keep token usage for the DeepSeek expense report. Failures must not block replies."""
        try:
            DeepSeekExpenseService(self.db, self.tenant_id).record_completion(
                client.model,
                client.last_usage,
            )
        except Exception:
            logger.exception("DeepSeek usage record failed tenant=%s", self.tenant_id)

    def _tool_result(self, conversation_id: str, call: dict[str, Any]) -> dict[str, Any]:
        function = call.get("function") if isinstance(call, dict) else {}
        if not isinstance(function, dict):
            function = {}
        name = str(function.get("name") or "")
        raw_args = function.get("arguments") or "{}"
        try:
            arguments = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except json.JSONDecodeError:
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name == "search_faqs":
            result = self.config.search_faqs(str(arguments.get("query") or ""))
        elif name == "request_human_assistance":
            reason = str(arguments.get("reason") or HANDOFF_UNKNOWN).strip()
            if reason not in {HANDOFF_UNKNOWN, HANDOFF_HUMAN, HANDOFF_PAYMENT_UNAVAILABLE}:
                reason = HANDOFF_UNKNOWN
            self._pending_handoff = reason
            result: dict[str, Any] = {"ok": True, "handoff": reason}
        elif name == "send_product_images":
            self._announce_catalog_lookup(conversation_id)
            result = self._send_product_images(conversation_id, arguments)
        else:
            if name in CATALOG_TOOL_NAMES:
                self._announce_catalog_lookup(conversation_id)
            result = self.store_tools.call_tool(name, arguments)
            if name == "list_payment_methods" and result.get("needs_human"):
                self._pending_handoff = HANDOFF_PAYMENT_UNAVAILABLE
                result = {
                    **result,
                    "customer_reply": payment_unavailable_reply(),
                }
        return {
            "role": "tool",
            "tool_call_id": str(call.get("id") or ""),
            "content": json.dumps(result, ensure_ascii=False),
        }

    def _send_product_images(self, conversation_id: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Send up to three public product photos on WhatsApp."""
        found = self.catalog.get_product_images(
            product_id=str(arguments.get("product_id") or ""),
            sku=str(arguments.get("sku") or ""),
            color=str(arguments.get("color") or ""),
        )
        if "error" in found:
            return found
        images = [str(url) for url in (found.get("images") or []) if str(url).startswith("https://")]
        if not images:
            return {"error": "This product has no public images", "sent": 0}
        sent = 0
        title = str(found.get("title") or "").strip()
        for index, url in enumerate(images[:MAX_IMAGES_PER_REPLY]):
            caption = title if index == 0 else ""
            try:
                self.inbox.reply_image_as_bot(conversation_id, url, caption)
                sent += 1
            except Exception:
                logger.exception(
                    "WhatsApp product image failed tenant=%s conversation=%s",
                    self.tenant_id,
                    conversation_id,
                )
                break
        if sent == 0:
            return {"error": "Could not send product images", "sent": 0}
        return {"ok": True, "title": title, "sent": sent}

    def _announce_catalog_lookup(self, conversation_id: str) -> None:
        """Tell the customer, once, that the catalog is being checked."""
        if self._catalog_notice_sent:
            return
        self._catalog_notice_sent = True
        notice = catalog_lookup_reply()
        greeted = False
        if self._first_reply:
            notice = with_greeting(self._store_name(), notice, first_reply=True)
            greeted = True
        try:
            self.inbox.reply_as_bot(conversation_id, notice)
            if greeted:
                self._first_reply = False
        except Exception:
            logger.exception(
                "WhatsApp catalog lookup notice failed tenant=%s conversation=%s",
                self.tenant_id,
                conversation_id,
            )

    def _history(self, conversation_id: str) -> list[dict[str, str]]:
        rows = (
            self.db.query(WhatsAppMessage)
            .filter(
                WhatsAppMessage.tenant_id == self.tenant_id,
                WhatsAppMessage.conversation_id == conversation_id,
            )
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(HISTORY_LIMIT)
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

    def _latest_inbound(self, conversation_id: str) -> WhatsAppMessage | None:
        return (
            self.db.query(WhatsAppMessage)
            .filter(
                WhatsAppMessage.tenant_id == self.tenant_id,
                WhatsAppMessage.conversation_id == conversation_id,
                WhatsAppMessage.direction == "inbound",
            )
            .order_by(WhatsAppMessage.created_at.desc())
            .first()
        )

    def _has_bot_reply(self, conversation_id: str) -> bool:
        return (
            self.db.query(WhatsAppMessage.id)
            .filter(
                WhatsAppMessage.tenant_id == self.tenant_id,
                WhatsAppMessage.conversation_id == conversation_id,
                WhatsAppMessage.sender == "bot",
            )
            .first()
            is not None
        )

    def _system_prompt(self) -> str:
        prompt = self.config.prompt_text()
        faqs = self.config.faq_context()
        parts = [prompt, SALES_FLOW_INSTRUCTIONS]
        if faqs:
            parts.append(faqs)
        return "\n\n".join(parts)

    def _store_name(self) -> str:
        tenant = self.db.get(Tenant, self.tenant_id)
        return (tenant.name if tenant else "") or "la tienda"

    def _settings(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )


def run_whatsapp_bot_replies(tenant_id: str, conversation_ids: list[str]) -> None:
    """Background entry point. Opens its own database session."""
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        WhatsAppBotService(db, tenant_id).reply_to_conversations(conversation_ids)
    except Exception:
        logger.exception("WhatsApp bot background task failed tenant=%s", tenant_id)
    finally:
        db.close()
