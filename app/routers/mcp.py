"""Tenant store MCP endpoint for catalog products and payment methods."""

from __future__ import annotations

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
from app.services.product_mcp_protocol import handle_mcp_request
from app.services.store_mcp_service import StoreMcpService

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
    request: Request,
    db: Session,
    credentials: HTTPAuthorizationCredentials | None,
    x_tenant_id: str | None,
) -> str:
    token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else ""
    tenant_id = _tenant_from_mcp_token(db, token)
    if tenant_id:
        return tenant_id
    if not token:
        raise AppError("MCP token required", 401)
    user: User = get_current_user(credentials, db)
    ctx = get_tenant_context(x_tenant_id=x_tenant_id, user=user, db=db)
    return ctx.tenant.id


@router.post("")
async def mcp_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
) -> Response:
    try:
        tenant_id = _resolve_tenant_id(request, db, credentials, x_tenant_id)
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
    service = StoreMcpService(db, tenant_id)
    response = handle_mcp_request(service, payload)
    if response is None:
        return Response(status_code=202)
    return JSONResponse(content=response)
