from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.store_settings import StoreSettingsOut, StoreSettingsUpdate
from app.services.store_settings_service import StoreSettingsService
from app.services.product_catalog_mcp_service import product_mcp_url
from app.services.whatsapp_service import request_public_api_base, whatsapp_webhook_url

router = APIRouter(prefix="/store-settings", tags=["store-settings"])


def _service(ctx: TenantContext, db: Session) -> StoreSettingsService:
    return StoreSettingsService(db, tenant_id=ctx.tenant.id)


def _with_public_webhook(out: StoreSettingsOut, request: Request, tenant_id: str) -> StoreSettingsOut:
    """Replace a localhost callback URL with the public API host Meta can reach."""
    configured = get_settings().api_public_url
    current = out.whatsapp_webhook_url or ""
    mcp_current = out.product_mcp_url or ""
    local = any(
        host in value
        for host in ("localhost", "127.0.0.1")
        for value in (configured, current, mcp_current)
    )
    if not local:
        return out
    public_base = request_public_api_base(
        {key.lower(): value for key, value in request.headers.items()},
        fallback_scheme=request.url.scheme,
    )
    if public_base:
        out.whatsapp_webhook_url = whatsapp_webhook_url(tenant_id, public_base)
        out.product_mcp_url = product_mcp_url(public_base)
    return out


@router.get("", response_model=StoreSettingsOut)
def get_store_settings(
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreSettingsOut:
    try:
        return _with_public_webhook(_service(ctx, db).get_settings(), request, ctx.tenant.id)
    except AppError as exc:
        raise_http(exc)


@router.patch("", response_model=StoreSettingsOut)
def update_store_settings(
    payload: StoreSettingsUpdate,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreSettingsOut:
    try:
        return _with_public_webhook(
            _service(ctx, db).update_settings(payload),
            request,
            ctx.tenant.id,
        )
    except AppError as exc:
        raise_http(exc)
