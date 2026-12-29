"""Tenant agent prompt and FAQ management, scoped by channel."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.tenant import Tenant
from app.models.whatsapp_bot import WhatsAppBotFaq, WhatsAppBotPrompt
from app.schemas.whatsapp import (
    WhatsAppBotFaqIn,
    WhatsAppBotFaqOut,
    WhatsAppBotPromptOut,
)
from app.services.base import BaseService
from app.utils.whatsapp_bot_prompt import (
    BOT_CHANNELS,
    PROMPT_VERSION,
    is_legacy_prompt,
    render_default_prompt,
)


class WhatsAppBotConfigService(BaseService):
    """Reads and writes the stored agent prompt and FAQs for one tenant channel."""

    def __init__(self, db: Session, tenant_id: str, channel: str = "whatsapp"):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.channel = self._normalize_channel(channel)

    def get_prompt(self) -> WhatsAppBotPromptOut:
        row = self._ensure_prompt()
        return WhatsAppBotPromptOut(body=row.body, version=row.version, updated_at=row.updated_at)

    def prompt_text(self) -> str:
        """Return the prompt the bot must follow for this tenant and channel."""
        return self._ensure_prompt().body

    def update_prompt(self, body: str) -> WhatsAppBotPromptOut:
        text = (body or "").strip()
        if len(text) < 20:
            raise AppError("El prompt del asistente es demasiado corto")
        row = self._ensure_prompt()
        row.body = text
        row.version = PROMPT_VERSION
        self.commit()
        self.db.refresh(row)
        return WhatsAppBotPromptOut(body=row.body, version=row.version, updated_at=row.updated_at)

    def list_faqs(self) -> list[WhatsAppBotFaqOut]:
        rows = (
            self.db.query(WhatsAppBotFaq)
            .filter(
                WhatsAppBotFaq.tenant_id == self.tenant_id,
                WhatsAppBotFaq.channel == self.channel,
            )
            .order_by(WhatsAppBotFaq.sort_order.asc(), WhatsAppBotFaq.created_at.asc())
            .all()
        )
        return [WhatsAppBotFaqOut.model_validate(row) for row in rows]

    def enabled_faqs(self) -> list[WhatsAppBotFaq]:
        return (
            self.db.query(WhatsAppBotFaq)
            .filter(
                WhatsAppBotFaq.tenant_id == self.tenant_id,
                WhatsAppBotFaq.channel == self.channel,
                WhatsAppBotFaq.enabled.is_(True),
            )
            .order_by(WhatsAppBotFaq.sort_order.asc(), WhatsAppBotFaq.created_at.asc())
            .all()
        )

    def search_faqs(self, query: str) -> dict:
        """Return FAQs whose question or answer matches the customer query."""
        needle = (query or "").strip().lower()
        rows = self.enabled_faqs()
        if needle:
            rows = [
                row
                for row in rows
                if needle in (row.question or "").lower() or needle in (row.answer or "").lower()
            ]
        return {
            "count": len(rows),
            "faqs": [{"question": row.question, "answer": row.answer} for row in rows[:12]],
        }

    def create_faq(self, payload: WhatsAppBotFaqIn) -> WhatsAppBotFaqOut:
        row = WhatsAppBotFaq(
            tenant_id=self.tenant_id,
            channel=self.channel,
            question=payload.question.strip(),
            answer=payload.answer.strip(),
            sort_order=int(payload.sort_order or 0),
            enabled=bool(payload.enabled),
        )
        self.db.add(row)
        self.commit()
        self.db.refresh(row)
        return WhatsAppBotFaqOut.model_validate(row)

    def update_faq(self, faq_id: str, payload: WhatsAppBotFaqIn) -> WhatsAppBotFaqOut:
        row = self._faq(faq_id)
        row.question = payload.question.strip()
        row.answer = payload.answer.strip()
        row.sort_order = int(payload.sort_order or 0)
        row.enabled = bool(payload.enabled)
        self.commit()
        self.db.refresh(row)
        return WhatsAppBotFaqOut.model_validate(row)

    def delete_faq(self, faq_id: str) -> None:
        row = self._faq(faq_id)
        self.db.delete(row)
        self.commit()

    def faq_context(self) -> str:
        rows = self.enabled_faqs()
        if not rows:
            return ""
        lines = ["Preguntas frecuentes de esta tienda:"]
        for row in rows[:40]:
            lines.append(f"- P: {row.question}\n  R: {row.answer}")
        return "\n".join(lines)

    def _ensure_prompt(self) -> WhatsAppBotPrompt:
        row = (
            self.db.query(WhatsAppBotPrompt)
            .filter(
                WhatsAppBotPrompt.tenant_id == self.tenant_id,
                WhatsAppBotPrompt.channel == self.channel,
            )
            .first()
        )
        store_name = self._store_name()
        default_body = render_default_prompt(store_name, self.channel)
        if row is None:
            row = WhatsAppBotPrompt(
                tenant_id=self.tenant_id,
                channel=self.channel,
                body=default_body,
                version=PROMPT_VERSION,
            )
            self.db.add(row)
            self.commit()
            self.db.refresh(row)
            return row
        if is_legacy_prompt(row.body):
            row.body = default_body
            row.version = PROMPT_VERSION
            self.commit()
            self.db.refresh(row)
        return row

    def _faq(self, faq_id: str) -> WhatsAppBotFaq:
        row = (
            self.db.query(WhatsAppBotFaq)
            .filter(
                WhatsAppBotFaq.tenant_id == self.tenant_id,
                WhatsAppBotFaq.channel == self.channel,
                WhatsAppBotFaq.id == faq_id,
            )
            .first()
        )
        if row is None:
            raise NotFoundError("Pregunta frecuente no encontrada")
        return row

    def _store_name(self) -> str:
        tenant = self.db.get(Tenant, self.tenant_id)
        return (tenant.name if tenant else "") or "la tienda"

    @staticmethod
    def _normalize_channel(channel: str) -> str:
        value = (channel or "whatsapp").strip().lower()
        if value not in BOT_CHANNELS:
            raise AppError("Canal de asistente no válido")
        return value
