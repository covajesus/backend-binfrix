"""Admin moderation and visibility for product reviews."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.deps import get_tenant_context
from app.core.exceptions import AppError, raise_http
from app.core.tenant_context import TenantContext
from app.db.session import get_db
from app.schemas.product_review import ProductReviewAdminOut, ProductReviewVisibilityUpdate
from app.services.product_review_service import ProductReviewService

router = APIRouter(prefix="/product-reviews", tags=["product-reviews"])


def _service(ctx: TenantContext, db: Session) -> ProductReviewService:
    return ProductReviewService(db, tenant_id=ctx.tenant.id)


@router.get("", response_model=list[ProductReviewAdminOut])
def list_product_reviews(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> list[ProductReviewAdminOut]:
    return _service(ctx, db).list_admin_reviews()


@router.patch("/{review_id}", response_model=ProductReviewAdminOut)
def update_product_review_visibility(
    review_id: str,
    payload: ProductReviewVisibilityUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> ProductReviewAdminOut:
    try:
        return _service(ctx, db).update_visibility(review_id, payload)
    except AppError as exc:
        raise_http(exc)


@router.delete("/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product_review(
    review_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> None:
    try:
        _service(ctx, db).delete_review(review_id)
    except AppError as exc:
        raise_http(exc)
