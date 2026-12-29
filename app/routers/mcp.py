"""Tenant store MCP endpoint for ChatGPT, catalog tools, review import, and customer import."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_tenant_context
from app.core.exceptions import AppError
from app.db.session import get_db
from app.models.store_settings import StoreSettings
from app.models.user import User
from app.services.chatgpt_mcp_service import SERVER_INSTRUCTIONS, ChatGptMcpService
from app.services.product_mcp_protocol import handle_mcp_request

router = APIRouter(prefix="/mcp", tags=["mcp"])
bearer = HTTPBearer(auto_error=False)


def _tenant_from_mcp_token(db: Session, token: str) -> str | None:
    expected = (token or "").strip()
    if not expected:
        return None
    row = (
        db.query(StoreSettings)
        .filter(StoreSettings.product_mcp_token == expected)
        .first()
    )
    if row is None:
        return None
    return row.tenant_id


def _resolve_tenant_id(
    db: Session,
    credentials: HTTPAuthorizationCredentials | None,
    x_tenant_id: str | None,
    path_token: str = "",
) -> str:
    token = (path_token or "").strip()
    if not token:
        token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else ""
    tenant_id = _tenant_from_mcp_token(db, token)
    if tenant_id:
        return tenant_id
    if not token:
        raise AppError("MCP token required", 401)
    if path_token:
        raise AppError("MCP token required", 401)
    user: User = get_current_user(credentials, db)
    ctx = get_tenant_context(x_tenant_id=x_tenant_id, user=user, db=db)
    return ctx.tenant.id


def _wants_event_stream(request: Request) -> bool:
    accept = (request.headers.get("accept") or "").lower()
    return "text/event-stream" in accept and "application/json" not in accept


def _mcp_response(request: Request, payload: dict[str, Any] | None) -> Response:
    if payload is None:
        return Response(status_code=202)
    if _wants_event_stream(request):
        body = f"event: message\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        return Response(content=body, media_type="text/event-stream")
    return JSONResponse(content=payload)


async def _handle_mcp_post(
    request: Request,
    db: Session,
    credentials: HTTPAuthorizationCredentials | None,
    x_tenant_id: str | None,
    path_token: str = "",
) -> Response:
    try:
        tenant_id = _resolve_tenant_id(db, credentials, x_tenant_id, path_token)
    except AppError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    try:
        payload: Any = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}},
        )
    service = ChatGptMcpService(db, tenant_id)
    response = handle_mcp_request(service, payload, instructions=SERVER_INSTRUCTIONS)
    return _mcp_response(request, response)


@router.get("")
@router.get("/connect/{token}")
def mcp_stream() -> Response:
    """Streamable HTTP GET is unused; ChatGPT posts JSON-RPC messages."""
    return Response(status_code=405)


@router.post("")
async def mcp_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> Response:
    return await _handle_mcp_post(request, db, credentials, x_tenant_id)


@router.post("/connect/{token}")
async def mcp_chatgpt_endpoint(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """ChatGPT cannot send a custom API key, so the store MCP token travels in the URL."""
    return await _handle_mcp_post(request, db, None, None, path_token=token)
