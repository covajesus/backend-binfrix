"""Admin inbox, posts, and public Meta webhook for Facebook and Instagram."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.social import (
    SocialCommentOut,
    SocialConversationOut,
    SocialConversationUpdate,
    SocialPostOut,
    SocialReplyIn,
    SocialThreadOut,
)
from app.schemas.whatsapp import (
    WhatsAppBotFaqIn,
    WhatsAppBotFaqOut,
    WhatsAppBotPromptOut,
    WhatsAppBotPromptUpdate,
)
from app.services.social_bot_service import run_social_bot_replies
from app.services.social_inbox_service import SocialInboxService, SocialWebhookService
from app.services.social_posts_service import SocialPostsService
from app.services.whatsapp_bot_config_service import WhatsAppBotConfigService

router = APIRouter(tags=["social"])


def _inbox(ctx: TenantContext, db: Session, channel: str) -> SocialInboxService:
    return SocialInboxService(db, tenant_id=ctx.tenant.id, channel=channel)


def _posts(ctx: TenantContext, db: Session, channel: str) -> SocialPostsService:
    return SocialPostsService(db, tenant_id=ctx.tenant.id, channel=channel)


def _config(ctx: TenantContext, db: Session, channel: str) -> WhatsAppBotConfigService:
    return WhatsAppBotConfigService(db, tenant_id=ctx.tenant.id, channel=channel)


def _register_channel(channel: str) -> None:
    prefix = f"/{channel}"

    @router.get(f"{prefix}/conversations", response_model=list[SocialConversationOut])
    def list_conversations(
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> list[SocialConversationOut]:
        try:
            return _inbox(ctx, db, channel_name).list_conversations()
        except AppError as exc:
            raise_http(exc)

    @router.get(f"{prefix}/conversations/{{conversation_id}}", response_model=SocialThreadOut)
    def get_conversation(
        conversation_id: str,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> SocialThreadOut:
        try:
            return _inbox(ctx, db, channel_name).get_thread(conversation_id)
        except AppError as exc:
            raise_http(exc)

    @router.patch(f"{prefix}/conversations/{{conversation_id}}", response_model=SocialThreadOut)
    def update_conversation(
        conversation_id: str,
        payload: SocialConversationUpdate,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> SocialThreadOut:
        try:
            if payload.bot_enabled is None:
                return _inbox(ctx, db, channel_name).get_thread(conversation_id)
            return _inbox(ctx, db, channel_name).set_bot_enabled(conversation_id, payload.bot_enabled)
        except AppError as exc:
            raise_http(exc)

    @router.post(f"{prefix}/conversations/{{conversation_id}}/messages", response_model=SocialThreadOut)
    def reply_conversation(
        conversation_id: str,
        payload: SocialReplyIn,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> SocialThreadOut:
        try:
            return _inbox(ctx, db, channel_name).reply(conversation_id, payload.body)
        except AppError as exc:
            raise_http(exc)

    @router.delete(f"{prefix}/conversations/{{conversation_id}}")
    def delete_conversation(
        conversation_id: str,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> dict[str, bool]:
        try:
            _inbox(ctx, db, channel_name).delete_conversation(conversation_id)
            return {"ok": True}
        except AppError as exc:
            raise_http(exc)

    @router.get(f"{prefix}/posts", response_model=list[SocialPostOut])
    def list_posts(
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> list[SocialPostOut]:
        try:
            return _posts(ctx, db, channel_name).list_posts()
        except AppError as exc:
            raise_http(exc)

    @router.get(f"{prefix}/posts/{{post_id}}/comments", response_model=list[SocialCommentOut])
    def list_comments(
        post_id: str,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> list[SocialCommentOut]:
        try:
            return _posts(ctx, db, channel_name).list_comments(post_id)
        except AppError as exc:
            raise_http(exc)

    @router.post(f"{prefix}/comments/{{comment_id}}/replies")
    def reply_comment(
        comment_id: str,
        payload: SocialReplyIn,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> dict[str, str]:
        try:
            return _posts(ctx, db, channel_name).reply_comment(comment_id, payload)
        except AppError as exc:
            raise_http(exc)

    @router.get(f"{prefix}/bot-prompt", response_model=WhatsAppBotPromptOut)
    def get_bot_prompt(
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> WhatsAppBotPromptOut:
        try:
            return _config(ctx, db, channel_name).get_prompt()
        except AppError as exc:
            raise_http(exc)

    @router.put(f"{prefix}/bot-prompt", response_model=WhatsAppBotPromptOut)
    def update_bot_prompt(
        payload: WhatsAppBotPromptUpdate,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> WhatsAppBotPromptOut:
        try:
            return _config(ctx, db, channel_name).update_prompt(payload.body)
        except AppError as exc:
            raise_http(exc)

    @router.get(f"{prefix}/bot-faqs", response_model=list[WhatsAppBotFaqOut])
    def list_bot_faqs(
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> list[WhatsAppBotFaqOut]:
        try:
            return _config(ctx, db, channel_name).list_faqs()
        except AppError as exc:
            raise_http(exc)

    @router.post(f"{prefix}/bot-faqs", response_model=WhatsAppBotFaqOut)
    def create_bot_faq(
        payload: WhatsAppBotFaqIn,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> WhatsAppBotFaqOut:
        try:
            return _config(ctx, db, channel_name).create_faq(payload)
        except AppError as exc:
            raise_http(exc)

    @router.put(f"{prefix}/bot-faqs/{{faq_id}}", response_model=WhatsAppBotFaqOut)
    def update_bot_faq(
        faq_id: str,
        payload: WhatsAppBotFaqIn,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> WhatsAppBotFaqOut:
        try:
            return _config(ctx, db, channel_name).update_faq(faq_id, payload)
        except AppError as exc:
            raise_http(exc)

    @router.delete(f"{prefix}/bot-faqs/{{faq_id}}")
    def delete_bot_faq(
        faq_id: str,
        ctx: TenantContext = Depends(get_tenant_context),
        db: Session = Depends(get_db),
        channel_name: str = channel,
    ) -> dict[str, bool]:
        try:
            _config(ctx, db, channel_name).delete_faq(faq_id)
            return {"ok": True}
        except AppError as exc:
            raise_http(exc)


_register_channel("facebook")
_register_channel("instagram")


def _verify_response(db: Session, tenant_id: str | None, request: Request) -> PlainTextResponse:
    params = request.query_params
    try:
        challenge = SocialWebhookService(db).verify(
            tenant_id,
            str(params.get("hub.mode") or ""),
            str(params.get("hub.verify_token") or ""),
            str(params.get("hub.challenge") or ""),
        )
    except AppError as exc:
        raise_http(exc)
    return PlainTextResponse(content=challenge)


@router.get("/social/webhook", response_class=PlainTextResponse)
def verify_shared_webhook(request: Request, db: Session = Depends(get_db)) -> PlainTextResponse:
    return _verify_response(db, None, request)


@router.get("/social/webhook/{tenant_id}", response_class=PlainTextResponse)
def verify_tenant_webhook(
    tenant_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    return _verify_response(db, tenant_id, request)


async def _ingest(
    request: Request,
    db: Session,
    tenant_id: str | None,
    background_tasks: BackgroundTasks,
) -> dict[str, bool]:
    raw = await request.body()
    try:
        payload: dict[str, Any] = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        resolved_tenant, conversation_ids = SocialWebhookService(db).ingest(
            payload,
            tenant_id=tenant_id,
            raw_body=raw,
            signature=request.headers.get("x-hub-signature-256", ""),
        )
    except AppError as exc:
        raise_http(exc)
    if resolved_tenant and conversation_ids:
        background_tasks.add_task(run_social_bot_replies, resolved_tenant, conversation_ids)
    return {"ok": True}


@router.post("/social/webhook")
async def receive_shared_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await _ingest(request, db, None, background_tasks)


@router.post("/social/webhook/{tenant_id}")
async def receive_tenant_webhook(
    tenant_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await _ingest(request, db, tenant_id, background_tasks)
