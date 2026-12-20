"""Admin endpoints for merchant custom storefront domains."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.store_custom_domain import StoreCustomDomainOut, StoreCustomDomainUpsert
from app.services.store_custom_domain_service import StoreCustomDomainService

router = APIRouter(prefix="/custom-domains", tags=["custom-domains"])


def _service(ctx: TenantContext, db: Session) -> StoreCustomDomainService:
    return StoreCustomDomainService(db, tenant_id=ctx.tenant.id)


@router.get("", response_model=StoreCustomDomainOut)
def get_custom_domain(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreCustomDomainOut:
    try:
        return _service(ctx, db).get_domain()
    except AppError as exc:
        raise_http(exc)


@router.put("", response_model=StoreCustomDomainOut)
def attach_custom_domain(
    payload: StoreCustomDomainUpsert,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreCustomDomainOut:
    try:
        return _service(ctx, db).attach_domain(payload.hostname)
    except AppError as exc:
        raise_http(exc)


@router.post("/verify", response_model=StoreCustomDomainOut)
def verify_custom_domain(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreCustomDomainOut:
    try:
        return _service(ctx, db).verify_domain()
    except AppError as exc:
        raise_http(exc)


@router.delete("", response_model=StoreCustomDomainOut)
def remove_custom_domain(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> StoreCustomDomainOut:
    try:
        return _service(ctx, db).remove_domain()
    except AppError as exc:
        raise_http(exc)
