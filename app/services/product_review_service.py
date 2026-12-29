"""Repository and service for verified-buyer reviews, imported reviews, and demonstration examples."""

from datetime import datetime, timezone
import hashlib

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.models.catalog import CatalogProduct
from app.models.customer import Customer
from app.models.order import Order
from app.models.product_review import ImportedProductReview, ProductReview, ProductReviewExample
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
                ProductReview.testing_status_id == 0,
            )
            .group_by(ProductReview.product_id)
            .all()
        )
        totals: dict[str, list[float]] = {}
        for product_id, average, count in rows:
            totals[str(product_id)] = [float(average or 0) * int(count or 0), float(count or 0)]
        imported = (
            self.db.query(
                ImportedProductReview.product_id,
                func.sum(ImportedProductReview.rating),
                func.count(ImportedProductReview.id),
            )
            .filter(
                ImportedProductReview.tenant_id == tenant_id,
                ImportedProductReview.is_visible.is_(True),
                ImportedProductReview.testing_status_id == 0,
            )
            .group_by(ImportedProductReview.product_id)
            .all()
        )
        for product_id, rating_sum, count in imported:
            key = str(product_id)
            current = totals.get(key, [0.0, 0.0])
            totals[key] = [current[0] + float(rating_sum or 0), current[1] + float(count or 0)]
        return [
            (product_id, round(total / count, 1), int(count))
            for product_id, (total, count) in totals.items()
            if count
        ]

    def list_public_for_product(self, tenant_id: str, product_id: str) -> list[ProductReview]:
        return (
            self.db.query(ProductReview)
            .filter(
                ProductReview.tenant_id == tenant_id,
                ProductReview.product_id == product_id,
                ProductReview.status == PUBLIC_REVIEW_STATUS,
                ProductReview.is_visible.is_(True),
                ProductReview.testing_status_id == 0,
            )
            .order_by(ProductReview.created_at.desc())
            .all()
        )

    def list_visible_imported(self, tenant_id: str, product_id: str) -> list[ImportedProductReview]:
        return (
            self.db.query(ImportedProductReview)
            .filter(
                ImportedProductReview.tenant_id == tenant_id,
                ImportedProductReview.product_id == product_id,
                ImportedProductReview.is_visible.is_(True),
                ImportedProductReview.testing_status_id == 0,
            )
            .order_by(ImportedProductReview.created_at.desc())
            .all()
        )

    def list_imported_for_tenant(self, tenant_id: str) -> list[ImportedProductReview]:
        return (
            self.db.query(ImportedProductReview)
            .filter(ImportedProductReview.tenant_id == tenant_id)
            .order_by(ImportedProductReview.created_at.desc())
            .all()
        )

    def get_imported(self, tenant_id: str, review_id: str) -> ImportedProductReview | None:
        return (
            self.db.query(ImportedProductReview)
            .filter(ImportedProductReview.tenant_id == tenant_id, ImportedProductReview.id == review_id)
            .first()
        )

    def find_imported_by_source(self, tenant_id: str, source_key: str) -> ImportedProductReview | None:
        return (
            self.db.query(ImportedProductReview)
            .filter(
                ImportedProductReview.tenant_id == tenant_id,
                ImportedProductReview.source_key == source_key,
            )
            .first()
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
            testing_status_id=0,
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


def _imported_out(review: ImportedProductReview) -> ProductReviewOut:
    return ProductReviewOut(
        id=review.id,
        product_id=review.product_id,
        customer_name=review.author_name,
        rating=review.rating,
        comment=review.comment,
        created_at=review.created_at,
        is_demo=False,
        status="imported",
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
        imported = [
            _imported_out(row) for row in self.repo.list_visible_imported(tenant.id, product_id)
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
            reviews=[*authentic, *imported, *examples],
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
        """Public averages from approved buyer reviews and visible imported historical reviews."""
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
                    testing_status_id=int(review.testing_status_id or 0),
                    created_at=review.created_at,
                )
            )
        for review in self.repo.list_imported_for_tenant(tenant_id):
            rows.append(
                ProductReviewAdminOut(
                    id=review.id,
                    kind="imported",
                    product_id=review.product_id,
                    product_title=titles.get(review.product_id, ""),
                    author_name=review.author_name,
                    rating=review.rating,
                    comment=review.comment,
                    status="imported",
                    is_visible=bool(review.is_visible),
                    is_demo=False,
                    testing_status_id=int(review.testing_status_id or 0),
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
                    testing_status_id=1 if int(example.testing_status_id or 0) == 1 else 0,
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
                testing_status_id=int(authentic.testing_status_id or 0),
                created_at=authentic.created_at,
            )

        imported = self.repo.get_imported(tenant_id, review_id)
        if imported is not None:
            if payload.status is not None:
                raise AppError("Las reseñas importadas solo cambian de visibilidad.")
            if payload.is_visible is None:
                raise AppError("Indica si la reseña importada debe verse.")
            imported.is_visible = bool(payload.is_visible)
            self.repo.save()
            self.repo.db.refresh(imported)
            return ProductReviewAdminOut(
                id=imported.id,
                kind="imported",
                product_id=imported.product_id,
                product_title=titles.get(imported.product_id, ""),
                author_name=imported.author_name,
                rating=imported.rating,
                comment=imported.comment,
                status="imported",
                is_visible=bool(imported.is_visible),
                is_demo=False,
                testing_status_id=int(imported.testing_status_id or 0),
                created_at=imported.created_at,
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
            testing_status_id=1 if int(example.testing_status_id or 0) == 1 else 0,
            created_at=example.created_at,
        )

    def import_legacy_reviews(self, reviews: list[dict]) -> dict:
        """Insert historical reviews copied from the previous website. Existing rows stay unchanged."""
        tenant_id = self._require_tenant()
        inserted = 0
        skipped = 0
        errors: list[dict] = []
        for index, raw in enumerate(reviews):
            try:
                created = self._import_one(tenant_id, raw if isinstance(raw, dict) else {})
            except AppError as exc:
                errors.append({"index": index, "error": exc.message})
                continue
            if created:
                inserted += 1
            else:
                skipped += 1
        if inserted:
            self.repo.save()
        return {
            "inserted": inserted,
            "skipped_existing": skipped,
            "errors": errors,
            "deleted": 0,
        }

    def _import_one(self, tenant_id: str, raw: dict) -> bool:
        source_url = str(raw.get("source_url") or "").strip()
        if not source_url.startswith(("http://", "https://")):
            raise AppError("Cada reseña necesita la URL de la web anterior.")
        author = str(raw.get("author_name") or raw.get("customer_name") or "").strip()
        comment = str(raw.get("comment") or "").strip()
        if len(author) < 2:
            raise AppError("Cada reseña necesita el nombre del autor original.")
        if len(comment) < 3:
            raise AppError("Cada reseña necesita el comentario original.")
        try:
            rating = int(raw.get("rating"))
        except (TypeError, ValueError) as exc:
            raise AppError("La valoración debe ser un número entero del 1 al 5.") from exc
        if rating < 1 or rating > 5:
            raise AppError("La valoración debe ser un número entero del 1 al 5.")
        if int(raw.get("testing_status_id") or 0) == 1:
            raise AppError("Las reseñas de prueba no se importan como reseñas históricas.")
        product = self._match_product(tenant_id, raw)
        reviewed_at = _parse_review_date(raw.get("reviewed_at") or raw.get("created_at"))
        external_id = str(raw.get("external_id") or "").strip()
        source_key = external_id[:80] if external_id else _source_key(
            source_url, product.id, author, rating, comment, reviewed_at
        )
        if self.repo.find_imported_by_source(tenant_id, source_key) is not None:
            return False
        self.repo.db.add(
            ImportedProductReview(
                tenant_id=tenant_id,
                product_id=product.id,
                source_key=source_key,
                source_url=source_url[:500],
                author_name=author[:160],
                rating=rating,
                comment=comment[:1200],
                is_visible=True,
                testing_status_id=0,
                created_at=reviewed_at,
            )
        )
        return True

    def _match_product(self, tenant_id: str, raw: dict) -> CatalogProduct:
        product_id = str(raw.get("product_id") or "").strip()
        sku = str(raw.get("sku") or "").strip()
        title = str(raw.get("product_title") or raw.get("product_name") or "").strip()
        query = self.repo.db.query(CatalogProduct).filter(CatalogProduct.tenant_id == tenant_id)
        if product_id:
            product = query.filter(CatalogProduct.id == product_id).first()
            if product is None:
                raise AppError("Producto no encontrado en esta tienda.")
            return product
        if sku:
            product = query.filter(CatalogProduct.sku == sku).first()
            if product is None:
                raise AppError("SKU no encontrado en esta tienda.")
            return product
        if title:
            matches = query.filter(CatalogProduct.title == title).all()
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise AppError("Hay varios productos con ese nombre. Usa product_id o sku.")
            raise AppError("Producto no encontrado en esta tienda.")
        raise AppError("Indica product_id, sku o product_title.")

    def _require_tenant(self) -> str:
        if not self.tenant_id:
            raise ForbiddenError("Tenant requerido")
        return self.tenant_id


def _parse_review_date(value) -> datetime:
    text = str(value or "").strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError("La fecha de la reseña no es válida.") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _source_key(
    source_url: str,
    product_id: str,
    author: str,
    rating: int,
    comment: str,
    reviewed_at: datetime,
) -> str:
    raw = "|".join(
        [source_url, product_id, author, str(rating), comment, reviewed_at.isoformat()]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:80]
