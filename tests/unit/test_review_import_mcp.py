"""Historical review import through the ChatGPT MCP tools."""

from datetime import date

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.customer import Customer
from app.models.product_review import ImportedProductReview, ProductReview
from app.models.tenant import Tenant
from app.services.chatgpt_mcp_service import ChatGptMcpService
from app.services.product_mcp_protocol import handle_mcp_request
from app.services.product_review_service import ProductReviewService
from app.services.store_mcp_service import StoreMcpService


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


def _store(db):
    tenant = Tenant(id="tenant-1", name="Comfy", slug="comfy", status="active")
    db.add(tenant)
    db.flush()
    product = CatalogProduct(
        id="prod-1",
        tenant_id=tenant.id,
        sku="SKU-1",
        title="Edredones de Algodón",
        price=1000,
        status="active",
    )
    customer = Customer(
        id="cust-1",
        tenant_id=tenant.id,
        first_name="Ana",
        last_name="Lopez",
        email="ana@example.com",
        created_at=date(2026, 1, 1),
    )
    db.add_all([product, customer])
    db.commit()
    return tenant, product, customer


def test_import_keeps_existing_reviews_and_skips_duplicates(db):
    tenant, product, customer = _store(db)
    existing = ProductReview(
        tenant_id=tenant.id,
        product_id=product.id,
        customer_name="Ana Lopez",
        rating=4,
        comment="Texto original",
        status_id=1,
        is_visible=True,
    )
    db.add(existing)
    db.commit()

    service = ProductReviewService(db, tenant_id=tenant.id)
    payload = [
        {
            "sku": "SKU-1",
            "author_name": "María L.",
            "rating": 5,
            "comment": "Llegó suave.",
            "source_url": "https://old.example/product/duvet",
            "reviewed_at": "2025-11-02T10:00:00",
            "external_id": "old-1",
        }
    ]
    first = service.import_legacy_reviews(payload)
    second = service.import_legacy_reviews(payload)
    db.refresh(existing)

    assert first["inserted"] == 1
    assert first["deleted"] == 0
    assert second["inserted"] == 0
    assert second["skipped_existing"] == 1
    assert existing.comment == "Texto original"
    assert db.query(ProductReview).count() == 1
    assert db.query(ImportedProductReview).count() == 1

    public = service.list_reviews(tenant.slug, product.id)
    assert {row.comment for row in public.reviews} == {"Texto original", "Llegó suave."}
    summaries = service.list_summaries(tenant.slug)
    assert summaries[0].review_count == 2
    assert summaries[0].rating_average == 4.5


def test_chatgpt_mcp_lists_import_tools_and_whatsapp_does_not(db):
    tenant, _product, _customer = _store(db)
    chatgpt = ChatGptMcpService(db, tenant.id)
    names = {tool["name"] for tool in chatgpt.tool_definitions()}
    whatsapp = {tool["name"] for tool in StoreMcpService(db, tenant.id).tool_definitions()}

    assert "import_product_reviews" in names
    assert "read_old_site_page" in names
    assert "assign_review_customer" in names
    assert "list_product_reviews" in names
    assert "import_product_reviews" not in whatsapp
    assert "assign_review_customer" not in whatsapp

    response = handle_mcp_request(
        chatgpt,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "import_product_reviews",
                "arguments": {
                    "reviews": [
                        {
                            "product_title": "Edredones de Algodón",
                            "author_name": "Carlos R.",
                            "rating": 4,
                            "comment": "Buen tamaño.",
                            "source_url": "https://old.example/reviews",
                        }
                    ]
                },
            },
        },
        instructions="Never invent ratings.",
    )
    text = response["result"]["content"][0]["text"]
    assert '"inserted": 1' in text


def test_import_rejects_missing_source_and_private_urls(db):
    tenant, _product, _customer = _store(db)
    service = ChatGptMcpService(db, tenant.id)
    rejected = service.call_tool(
        "import_product_reviews",
        {
            "reviews": [
                {
                    "sku": "SKU-1",
                    "author_name": "Luis",
                    "rating": 5,
                    "comment": "Sin origen.",
                }
            ]
        },
    )
    blocked = service.call_tool("read_old_site_page", {"url": "http://127.0.0.1/reviews"})

    assert rejected["inserted"] == 0
    assert rejected["errors"]
    assert "error" in blocked
