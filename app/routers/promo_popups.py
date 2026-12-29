"""Admin list and updates for catalog promo popups."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.promo_popup import PromoPopupAdminOut, PromoPopupUpdate
from app.services.promo_popup_service import PromoPopupService

router = APIRouter(prefix="/promo-popups", tags=["promo-popups"])


def _service(ctx: TenantContext, db: Session) -> PromoPopupService:
    return PromoPopupService(db, tenant_id=ctx.tenant.id)


@router.get("", response_model=list[PromoPopupAdminOut])
def list_promo_popups(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[PromoPopupAdminOut]:
    return _service(ctx, db).list_admin()


@router.patch("/{popup_id}", response_model=PromoPopupAdminOut)
def update_promo_popup(
    popup_id: str,
    payload: PromoPopupUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> PromoPopupAdminOut:
    try:
        return _service(ctx, db).update(popup_id, payload)
    except AppError as exc:
        raise_http(exc)
