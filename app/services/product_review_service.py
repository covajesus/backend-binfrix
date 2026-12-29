"""Repository and service for verified-buyer product reviews."""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.customer import Customer
from app.models.order import Order
from app.models.product_review import ProductReview
from app.models.tenant import Tenant
from app.schemas.product_review import (
    ProductReviewCreate,
    ProductReviewOut,
    ProductReviewSummaryOut,
    ProductReviewsResponse,
)


class ProductReviewRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_tenant_by_slug(self, slug: str) -> Tenant:
        tenant = self.db.query(Tenant).filter(Tenant.slug == slug).first()
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return tenant

    def summaries_for_tenant(self, tenant_id: str) -> list[tuple[str, float, int]]:
        """Return product id, average rating, and review count for one tenant."""
        rows = (
            self.db.query(
                ProductReview.product_id,
                func.avg(ProductReview.rating),
                func.count(ProductReview.id),
            )
            .filter(ProductReview.tenant_id == tenant_id)
            .group_by(ProductReview.product_id)
            .all()
        )
        return [
            (str(product_id), round(float(average or 0), 1), int(count or 0))
            for product_id, average, count in rows
        ]

    def list_for_product(self, tenant_id: str, product_id: str) -> list[ProductReview]:
        return (
            self.db.query(ProductReview)
            .filter(
                ProductReview.tenant_id == tenant_id,
                ProductReview.product_id == product_id,
            )
            .order_by(ProductReview.created_at.desc())
            .all()
        )

    def has_verified_purchase(self, tenant_id: str, customer_id: str, product_id: str) -> bool:
        """Return True only when the registered customer has an order containing product_id."""
        orders = (
            self.db.query(Order)
            .filter(
                Order.tenant_id == tenant_id,
                Order.customer_id == customer_id,
            )
            .all()
        )
        for order in orders:
            for item in order.items or []:
                if not isinstance(item, dict):
                    continue
                item_pid = str(item.get("product_id") or item.get("id") or "").strip()
                if item_pid == product_id:
                    return True
        return False

    def create(
        self,
        tenant_id: str,
        product_id: str,
        customer: Customer,
        rating: int,
        comment: str,
    ) -> ProductReview:
        review = ProductReview(
            tenant_id=tenant_id,
            product_id=product_id,
            customer_id=customer.id,
            customer_name=(customer.name or customer.email or "Cliente").strip(),
            rating=rating,
            comment=comment.strip(),
        )
        self.db.add(review)
        self.db.commit()
        self.db.refresh(review)
        return review


class ProductReviewService:
    def __init__(self, db: Session):
        self.repo = ProductReviewRepository(db)

    def list_reviews(
        self,
        tenant_slug: str,
        product_id: str,
        customer: Customer | None = None,
    ) -> ProductReviewsResponse:
        tenant = self.repo.get_tenant_by_slug(tenant_slug)
        rows = self.repo.list_for_product(tenant.id, product_id)
        can_review = False
        reason = "Inicia sesión con tu cuenta de cliente para dejar una reseña."
        if customer is not None and customer.tenant_id == tenant.id:
            if self.repo.has_verified_purchase(tenant.id, customer.id, product_id):
                can_review = True
                reason = ""
            else:
                reason = "Solo puedes comentar productos que hayas comprado con tu cuenta registrada."
        return ProductReviewsResponse(
            reviews=[ProductReviewOut.model_validate(r) for r in rows],
            can_review=can_review,
            reason=reason,
        )

    def create_review(
        self,
        tenant_slug: str,
        product_id: str,
        customer: Customer,
        payload: ProductReviewCreate,
    ) -> ProductReviewOut:
        tenant = self.repo.get_tenant_by_slug(tenant_slug)
        if customer.tenant_id != tenant.id:
            raise ForbiddenError("No tienes permiso para comentar en esta tienda.")
        if not self.repo.has_verified_purchase(tenant.id, customer.id, product_id):
            raise ForbiddenError(
                "Solo clientes registrados que compraron este producto pueden dejar una reseña."
            )
        review = self.repo.create(
            tenant_id=tenant.id,
            product_id=product_id,
            customer=customer,
            rating=payload.rating,
            comment=payload.comment,
        )
        return ProductReviewOut.model_validate(review)

    def list_summaries(self, tenant_slug: str) -> list[ProductReviewSummaryOut]:
        """Public rating averages computed only from stored verified-buyer reviews."""
        tenant = self.repo.get_tenant_by_slug(tenant_slug)
        return [
            ProductReviewSummaryOut(
                product_id=product_id,
                rating_average=average,
                review_count=count,
            )
            for product_id, average, count in self.repo.summaries_for_tenant(tenant.id)
        ]
