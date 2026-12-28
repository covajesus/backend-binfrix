"""Admin inbox and public Meta webhook for WhatsApp Cloud API."""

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
from app.schemas.whatsapp import (
    WhatsAppConversationOut,
    WhatsAppReplyIn,
    WhatsAppThreadOut,
)
from app.services.whatsapp_bot_service import run_whatsapp_bot_replies
from app.services.whatsapp_service import WhatsAppService, WhatsAppWebhookService

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


def _service(ctx: TenantContext, db: Session) -> WhatsAppService:
    return WhatsAppService(db, tenant_id=ctx.tenant.id)


@router.get("/conversations", response_model=list[WhatsAppConversationOut])
def list_conversations(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[WhatsAppConversationOut]:
    try:
        return _service(ctx, db).list_conversations()
    except AppError as exc:
        raise_http(exc)


@router.get("/conversations/{conversation_id}", response_model=WhatsAppThreadOut)
def get_conversation(
    conversation_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> WhatsAppThreadOut:
    try:
        return _service(ctx, db).get_thread(conversation_id)
    except AppError as exc:
        raise_http(exc)


@router.post("/conversations/{conversation_id}/messages", response_model=WhatsAppThreadOut)
def reply_conversation(
    conversation_id: str,
    payload: WhatsAppReplyIn,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> WhatsAppThreadOut:
    try:
        return _service(ctx, db).reply(conversation_id, payload.body)
    except AppError as exc:
        raise_http(exc)


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    try:
        _service(ctx, db).delete_conversation(conversation_id)
        return {"ok": True}
    except AppError as exc:
        raise_http(exc)


def _verify_response(
    db: Session,
    tenant_id: str | None,
    request: Request,
) -> PlainTextResponse:
    params = request.query_params
    try:
        challenge = WhatsAppWebhookService(db).verify(
            tenant_id,
            str(params.get("hub.mode") or ""),
            str(params.get("hub.verify_token") or ""),
            str(params.get("hub.challenge") or ""),
        )
    except AppError as exc:
        raise_http(exc)
    return PlainTextResponse(content=challenge)


@router.get("/webhook", response_class=PlainTextResponse)
def verify_shared_webhook(request: Request, db: Session = Depends(get_db)) -> PlainTextResponse:
    return _verify_response(db, None, request)


@router.get("/webhook/{tenant_id}", response_class=PlainTextResponse)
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
        resolved_tenant, conversation_ids = WhatsAppWebhookService(db).ingest(
            payload,
            tenant_id=tenant_id,
            raw_body=raw,
            signature=request.headers.get("x-hub-signature-256", ""),
        )
    except AppError as exc:
        raise_http(exc)
    if resolved_tenant and conversation_ids:
        background_tasks.add_task(run_whatsapp_bot_replies, resolved_tenant, conversation_ids)
    return {"ok": True}


@router.post("/webhook")
async def receive_shared_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await _ingest(request, db, None, background_tasks)


@router.post("/webhook/{tenant_id}")
async def receive_tenant_webhook(
    tenant_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    return await _ingest(request, db, tenant_id, background_tasks)
