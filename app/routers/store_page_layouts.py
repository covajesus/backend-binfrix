"""Admin endpoints for the storefront home-page block layout."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.store_page_layout import StorePageLayoutOut, StorePageLayoutUpdate
from app.services.store_page_layout_service import StorePageLayoutService

router = APIRouter(prefix="/page-layout", tags=["page-layout"])


def _service(ctx: TenantContext, db: Session) -> StorePageLayoutService:
    return StorePageLayoutService(db, tenant_id=ctx.tenant.id)


@router.get("", response_model=StorePageLayoutOut)
def get_page_layout(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageLayoutOut:
    return _service(ctx, db).get_layout()


@router.put("", response_model=StorePageLayoutOut)
def save_page_layout(
    payload: StorePageLayoutUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageLayoutOut:
    try:
        return _service(ctx, db).save_layout(payload)
    except AppError as exc:
        raise_http(exc)
