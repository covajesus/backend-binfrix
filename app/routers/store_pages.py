"""Admin endpoints for storefront pages."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.store_page import (
    StorePageCreate,
    StorePageLayoutSave,
    StorePageOut,
    StorePageSummary,
    StorePageUpdate,
)
from app.services.store_page_service import StorePageService

router = APIRouter(prefix="/pages", tags=["pages"])


def _service(ctx: TenantContext, db: Session) -> StorePageService:
    return StorePageService(db, tenant_id=ctx.tenant.id)


@router.get("", response_model=list[StorePageSummary])
def list_pages(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[StorePageSummary]:
    return _service(ctx, db).list_pages()


@router.post("", response_model=StorePageOut, status_code=status.HTTP_201_CREATED)
def create_page(
    payload: StorePageCreate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageOut:
    try:
        return _service(ctx, db).create_page(payload)
    except AppError as exc:
        raise_http(exc)


@router.get("/{page_id}", response_model=StorePageOut)
def get_page(
    page_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageOut:
    try:
        return _service(ctx, db).get_page(page_id)
    except AppError as exc:
        raise_http(exc)


@router.patch("/{page_id}", response_model=StorePageOut)
def update_page(
    page_id: str,
    payload: StorePageUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageOut:
    try:
        return _service(ctx, db).update_page(page_id, payload)
    except AppError as exc:
        raise_http(exc)


@router.put("/{page_id}/layout", response_model=StorePageOut)
def save_page_layout(
    page_id: str,
    payload: StorePageLayoutSave,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StorePageOut:
    try:
        return _service(ctx, db).save_page_layout(page_id, payload)
    except AppError as exc:
        raise_http(exc)


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_page(
    page_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> None:
    try:
        _service(ctx, db).delete_page(page_id)
    except AppError as exc:
        raise_http(exc)
