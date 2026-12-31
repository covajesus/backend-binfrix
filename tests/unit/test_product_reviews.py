"""Moderation, visibility, and spreadsheet test reviews."""

from datetime import date

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.customer import Customer
from app.models.order import Order
from app.models.product_review import ProductReview
from app.models.tenant import Tenant
from app.schemas.product_review import ProductReviewCreate, ProductReviewVisibilityUpdate
from app.services.product_review_service import ProductReviewService


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def _tenant_graph(db):
    tenant = Tenant(id="tenant-1", name="Comfy", slug="comfy", status="active")
    db.add(tenant)
    db.flush()
    product = CatalogProduct(
        id="prod-1",
        tenant_id=tenant.id,
        sku="SKU-1",
        title="Edredones de Algodón",
        price=1000,
    )
    customer = Customer(
        id="cust-1",
        tenant_id=tenant.id,
        first_name="Ana",
        last_name="Lopez",
        email="ana@example.com",
        created_at=date(2026, 1, 1),
    )
    order = Order(
        id="order-1",
        tenant_id=tenant.id,
        customer_id=customer.id,
        order_number="1001",
        customer_name="Ana Lopez",
        customer_email="ana@example.com",
        items=[{"product_id": product.id, "quantity": 1}],
        total=1000,
        created_at=date(2026, 1, 2),
    )
    db.add_all([product, customer, order])
    db.commit()
    return tenant, product, customer


def test_new_authentic_review_stays_hidden_until_approved(db):
    tenant, product, customer = _tenant_graph(db)
    service = ProductReviewService(db, tenant_id=tenant.id)
    created = service.create_review(
        tenant.slug,
        product.id,
        customer,
        ProductReviewCreate(rating=5, comment="Muy suave."),
    )
    assert created.status_id == 0
    stored = db.query(ProductReview).filter(ProductReview.id == created.id).one()
    assert stored.testing_status_id == 0
    assert stored.customer_id == customer.id
    assert created.customer_name == "Ana Lopez"
    public = service.list_reviews(tenant.slug, product.id)
    assert public.reviews == []
    assert service.list_summaries(tenant.slug) == []

    service.update_visibility(
        created.id,
        ProductReviewVisibilityUpdate(status_id=1, is_visible=True),
    )
    public = service.list_reviews(tenant.slug, product.id)
    assert len(public.reviews) == 1
    assert public.reviews[0].is_demo is False
    assert public.reviews[0].comment == "Muy suave."
    summaries = service.list_summaries(tenant.slug)
    assert summaries[0].review_count == 1
    assert summaries[0].rating_average == 5


def test_spreadsheet_test_reviews_stay_hidden_and_flagged(db):
    tenant, product, _customer = _tenant_graph(db)
    service = ProductReviewService(db, tenant_id=tenant.id)
    result = service.import_test_reviews(
        [
            {
                "sku": product.sku,
                "rating": 5,
                "comment": "Comentario de prueba del excel.",
                "testing_status_id": 1,
            }
        ]
    )
    assert result["inserted"] == 1
    stored = db.query(ProductReview).filter(ProductReview.product_id == product.id).one()
    assert stored.testing_status_id == 1
    assert stored.is_visible is False
    assert stored.comment == "Comentario de prueba del excel."
    assert stored.customer_id is None
    assert stored.customer_name == ""
    assert service.list_reviews(tenant.slug, product.id).reviews == []
    assert service.list_summaries(tenant.slug) == []
    again = service.import_test_reviews(
        [
            {
                "sku": product.sku,
                "rating": 5,
                "comment": "Comentario de prueba del excel.",
                "testing_status_id": 1,
            }
        ]
    )
    assert again["inserted"] == 0
    assert again["skipped_existing"] == 1

    service.update_visibility(stored.id, ProductReviewVisibilityUpdate(is_visible=True))
    db.refresh(stored)
    assert stored.is_visible is True
    assert service.list_reviews(tenant.slug, product.id).reviews == []
    assert service.list_summaries(tenant.slug) == []


def test_visibility_patch_does_not_change_authentic_comment(db):
    tenant, product, customer = _tenant_graph(db)
    review = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_name="Ana Lopez",
        rating=4,
        comment="Texto original",
        status_id=1,
        is_visible=True,
    )
    db.add(review)
    db.commit()
    service = ProductReviewService(db, tenant_id=tenant.id)
    updated = service.update_visibility(review.id, ProductReviewVisibilityUpdate(is_visible=False))
    db.refresh(review)
    assert updated.comment == "Texto original"
    assert review.comment == "Texto original"
    assert review.rating == 4
    assert review.is_visible is False
    assert service.list_reviews(tenant.slug, product.id).reviews == []


def test_review_display_name_comes_from_customer_id(db):
    tenant, product, customer = _tenant_graph(db)
    review = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_id=customer.id,
        customer_name="Prueba",
        rating=5,
        comment="Texto de prueba",
        status_id=1,
        is_visible=True,
        testing_status_id=0,
    )
    db.add(review)
    db.commit()
    service = ProductReviewService(db, tenant_id=tenant.id)
    public = service.list_reviews(tenant.slug, product.id)
    admin = service.list_admin_reviews()
    assert public.reviews[0].customer_id == customer.id
    assert public.reviews[0].customer_name == "Ana Lopez"
    assert admin[0].author_name == "Ana Lopez"
    assert admin[0].customer_id == customer.id


def test_assign_customer_requires_test_review(db):
    tenant, product, customer = _tenant_graph(db)
    review = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_name="Prueba",
        rating=5,
        comment="Texto original",
        status_id=0,
        is_visible=False,
        testing_status_id=0,
    )
    test_review = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_name="",
        rating=4,
        comment="Reseña de prueba",
        status_id=0,
        is_visible=False,
        testing_status_id=1,
    )
    test_customer = Customer(
        id="cust-test",
        tenant_id=tenant.id,
        first_name="Cliente",
        last_name="Falso",
        email="falso@example.com",
        testing_status_id=1,
        created_at=date(2026, 1, 1),
    )
    db.add_all([review, test_review, test_customer])
    db.commit()
    service = ProductReviewService(db, tenant_id=tenant.id)

    assigned = service.assign_customer(test_review.id, test_customer.id)
    db.refresh(test_review)
    assert assigned.customer_id == test_customer.id
    assert assigned.author_name == "Cliente Falso"
    assert assigned.testing_status_id == 1
    assert test_review.comment == "Reseña de prueba"

    try:
        service.assign_customer(review.id, customer.id)
        raise AssertionError("non-test review should be rejected")
    except Exception as exc:
        assert "testing_status_id 1" in str(exc)


def test_admin_can_delete_a_pending_review(db):
    tenant, product, customer = _tenant_graph(db)
    review = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_id=customer.id,
        customer_name="Ana Lopez",
        rating=5,
        comment="Texto pendiente",
        status_id=0,
        is_visible=False,
    )
    db.add(review)
    db.commit()
    service = ProductReviewService(db, tenant_id=tenant.id)
    service.delete_review(review.id)
    assert db.query(ProductReview).filter(ProductReview.id == review.id).first() is None


