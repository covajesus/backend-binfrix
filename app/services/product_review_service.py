"""Repository and service for verified-buyer reviews and labeled demonstration examples."""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.models.catalog import CatalogProduct
from app.models.customer import Customer
from app.models.order import Order
from app.models.product_review import ProductReview, ProductReviewExample
from app.models.tenant import Tenant
from app.schemas.product_review import (
    ALLOWED_REVIEW_STATUSES,
    ProductReviewAdminOut,
    ProductReviewCreate,
    ProductReviewOut,
    ProductReviewSummaryOut,
    ProductReviewVisibilityUpdate,
    ProductReviewsResponse,
)

PUBLIC_REVIEW_STATUS = "approved"


class ProductReviewRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_tenant_by_slug(self, slug: str) -> Tenant:
        tenant = self.db.query(Tenant).filter(Tenant.slug == slug).first()
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return tenant

    def summaries_for_tenant(self, tenant_id: str) -> list[tuple[str, float, int]]:
        """Return product id, average rating, and review count for approved visible reviews."""
        rows = (
            self.db.query(
                ProductReview.product_id,
                func.avg(ProductReview.rating),
                func.count(ProductReview.id),
            )
            .filter(
                ProductReview.tenant_id == tenant_id,
                ProductReview.status == PUBLIC_REVIEW_STATUS,
                ProductReview.is_visible.is_(True),
            )
            .group_by(ProductReview.product_id)
            .all()
        )
        return [
            (str(product_id), round(float(average or 0), 1), int(count or 0))
            for product_id, average, count in rows
        ]

    def list_public_for_product(self, tenant_id: str, product_id: str) -> list[ProductReview]:
        return (
            self.db.query(ProductReview)
            .filter(
                ProductReview.tenant_id == tenant_id,
                ProductReview.product_id == product_id,
                ProductReview.status == PUBLIC_REVIEW_STATUS,
                ProductReview.is_visible.is_(True),
            )
            .order_by(ProductReview.created_at.desc())
            .all()
        )

    def list_visible_examples(self, tenant_id: str, product_id: str) -> list[ProductReviewExample]:
        return (
            self.db.query(ProductReviewExample)
            .filter(
                ProductReviewExample.tenant_id == tenant_id,
                ProductReviewExample.product_id == product_id,
                ProductReviewExample.is_visible.is_(True),
            )
            .order_by(ProductReviewExample.created_at.desc())
            .all()
        )

    def list_authentic_for_tenant(self, tenant_id: str) -> list[ProductReview]:
        return (
            self.db.query(ProductReview)
            .filter(ProductReview.tenant_id == tenant_id)
            .order_by(ProductReview.created_at.desc())
            .all()
        )

    def list_examples_for_tenant(self, tenant_id: str) -> list[ProductReviewExample]:
        return (
            self.db.query(ProductReviewExample)
            .filter(ProductReviewExample.tenant_id == tenant_id)
            .order_by(ProductReviewExample.created_at.desc())
            .all()
        )

    def product_titles(self, tenant_id: str) -> dict[str, str]:
        rows = (
            self.db.query(CatalogProduct.id, CatalogProduct.title)
            .filter(CatalogProduct.tenant_id == tenant_id)
            .all()
        )
        return {str(product_id): title or "" for product_id, title in rows}

    def get_authentic(self, tenant_id: str, review_id: str) -> ProductReview | None:
        return (
            self.db.query(ProductReview)
            .filter(ProductReview.tenant_id == tenant_id, ProductReview.id == review_id)
            .first()
        )

    def get_example(self, tenant_id: str, review_id: str) -> ProductReviewExample | None:
        return (
            self.db.query(ProductReviewExample)
            .filter(ProductReviewExample.tenant_id == tenant_id, ProductReviewExample.id == review_id)
            .first()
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
            customer_name=(
                f"{customer.first_name or ''} {customer.last_name or ''}".strip()
                or customer.email
                or "Cliente"
            ),
            rating=rating,
            comment=comment.strip(),
            status="pending",
            is_visible=False,
        )
        self.db.add(review)
        self.db.commit()
        self.db.refresh(review)
        return review

    def save(self) -> None:
        self.db.commit()


def _authentic_out(review: ProductReview) -> ProductReviewOut:
    return ProductReviewOut(
        id=review.id,
        product_id=review.product_id,
        customer_name=review.customer_name,
        rating=review.rating,
        comment=review.comment,
        created_at=review.created_at,
        is_demo=False,
        status=review.status,
    )


def _example_out(example: ProductReviewExample) -> ProductReviewOut:
    return ProductReviewOut(
        id=example.id,
        product_id=example.product_id,
        customer_name=example.display_name,
        rating=example.rating,
        comment=example.comment,
        created_at=example.created_at,
        is_demo=True,
        status="example",
    )


class ProductReviewService:
    def __init__(self, db: Session, tenant_id: str | None = None):
        self.repo = ProductReviewRepository(db)
        self.tenant_id = tenant_id

    def list_reviews(
        self,
        tenant_slug: str,
        product_id: str,
        customer: Customer | None = None,
    ) -> ProductReviewsResponse:
        tenant = self.repo.get_tenant_by_slug(tenant_slug)
        authentic = [
            _authentic_out(row) for row in self.repo.list_public_for_product(tenant.id, product_id)
        ]
        examples = [_example_out(row) for row in self.repo.list_visible_examples(tenant.id, product_id)]
        can_review = False
        reason = "Inicia sesión con tu cuenta de cliente para dejar una reseña."
        if customer is not None and customer.tenant_id == tenant.id:
            if self.repo.has_verified_purchase(tenant.id, customer.id, product_id):
                can_review = True
                reason = ""
            else:
                reason = "Solo puedes comentar productos que hayas comprado con tu cuenta registrada."
        return ProductReviewsResponse(
            reviews=[*authentic, *examples],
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
        return _authentic_out(review)

    def list_summaries(self, tenant_slug: str) -> list[ProductReviewSummaryOut]:
        """Public rating averages computed only from approved visible verified-buyer reviews."""
        tenant = self.repo.get_tenant_by_slug(tenant_slug)
        return [
            ProductReviewSummaryOut(
                product_id=product_id,
                rating_average=average,
                review_count=count,
            )
            for product_id, average, count in self.repo.summaries_for_tenant(tenant.id)
        ]

    def list_admin_reviews(self) -> list[ProductReviewAdminOut]:
        """Return every stored authentic review and demonstration example for this tenant."""
        tenant_id = self._require_tenant()
        titles = self.repo.product_titles(tenant_id)
        rows: list[ProductReviewAdminOut] = []
        for review in self.repo.list_authentic_for_tenant(tenant_id):
            rows.append(
                ProductReviewAdminOut(
                    id=review.id,
                    kind="authentic",
                    product_id=review.product_id,
                    product_title=titles.get(review.product_id, ""),
                    author_name=review.customer_name,
                    rating=review.rating,
                    comment=review.comment,
                    status=review.status,
                    is_visible=bool(review.is_visible),
                    is_demo=False,
                    created_at=review.created_at,
                )
            )
        for example in self.repo.list_examples_for_tenant(tenant_id):
            rows.append(
                ProductReviewAdminOut(
                    id=example.id,
                    kind="example",
                    product_id=example.product_id,
                    product_title=titles.get(example.product_id, ""),
                    author_name=example.display_name,
                    rating=example.rating,
                    comment=example.comment,
                    status="example",
                    is_visible=bool(example.is_visible),
                    is_demo=True,
                    created_at=example.created_at,
                )
            )
        rows.sort(key=lambda item: item.created_at, reverse=True)
        return rows

    def update_visibility(
        self,
        review_id: str,
        payload: ProductReviewVisibilityUpdate,
    ) -> ProductReviewAdminOut:
        """Change moderation or visibility only. Stored review text stays unchanged."""
        tenant_id = self._require_tenant()
        titles = self.repo.product_titles(tenant_id)
        authentic = self.repo.get_authentic(tenant_id, review_id)
        if authentic is not None:
            if payload.status is not None:
                status = payload.status.strip().lower()
                if status not in ALLOWED_REVIEW_STATUSES:
                    raise AppError("Estado de reseña no válido")
                authentic.status = status
                if status != PUBLIC_REVIEW_STATUS:
                    authentic.is_visible = False
                elif payload.is_visible is None:
                    authentic.is_visible = True
            if payload.is_visible is not None:
                if payload.is_visible and authentic.status != PUBLIC_REVIEW_STATUS:
                    raise AppError("Solo una reseña aprobada puede publicarse.")
                authentic.is_visible = bool(payload.is_visible)
            self.repo.save()
            self.repo.db.refresh(authentic)
            return ProductReviewAdminOut(
                id=authentic.id,
                kind="authentic",
                product_id=authentic.product_id,
                product_title=titles.get(authentic.product_id, ""),
                author_name=authentic.customer_name,
                rating=authentic.rating,
                comment=authentic.comment,
                status=authentic.status,
                is_visible=bool(authentic.is_visible),
                is_demo=False,
                created_at=authentic.created_at,
            )

        example = self.repo.get_example(tenant_id, review_id)
        if example is None:
            raise NotFoundError("Reseña no encontrada")
        if payload.status is not None:
            raise AppError("Las reseñas de demostración solo cambian de visibilidad.")
        if payload.is_visible is None:
            raise AppError("Indica si la reseña de demostración debe verse.")
        example.is_visible = bool(payload.is_visible)
        self.repo.save()
        self.repo.db.refresh(example)
        return ProductReviewAdminOut(
            id=example.id,
            kind="example",
            product_id=example.product_id,
            product_title=titles.get(example.product_id, ""),
            author_name=example.display_name,
            rating=example.rating,
            comment=example.comment,
            status="example",
            is_visible=bool(example.is_visible),
            is_demo=True,
            created_at=example.created_at,
        )

    def _require_tenant(self) -> str:
        if not self.tenant_id:
            raise ForbiddenError("Tenant requerido")
        return self.tenant_id
