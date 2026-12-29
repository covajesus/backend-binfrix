"""Shipping MCP quotes stay inside the current tenant."""

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.shipping_mcp_service import ShippingMcpService
from app.services.store_mcp_service import StoreMcpService
from app.services.product_mcp_protocol import handle_mcp_request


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


def _seed(db, tenant_id: str, slug: str, sku: str, price: int, shipping: int) -> None:
    db.add(Tenant(id=tenant_id, name=slug, slug=slug))
    db.flush()
    db.add(
        StoreSettings(
            tenant_id=tenant_id,
            store_url=f"https://{slug}.example",
            shipping_amount=shipping,
            product_mcp_token=f"mcp-{slug}",
        )
    )
    db.add(
        CatalogProduct(
            tenant_id=tenant_id,
            sku=sku,
            title=sku,
            description=sku,
            category="Ropa",
            status="active",
            price=price,
            stock=4,
        )
    )
    db.commit()


def test_quote_adds_this_store_shipping_only(db):
    _seed(db, "tenant-a", "comfy", "COM-1", 1395, 80)
    _seed(db, "tenant-b", "otra", "OTR-1", 900, 20)

    quote = ShippingMcpService(db, "tenant-a").quote_order_total(
        [{"sku": "COM-1", "quantity": 2}]
    )
    denied = ShippingMcpService(db, "tenant-a").quote_order_total(
        [{"sku": "OTR-1", "quantity": 1}]
    )

    assert quote["subtotal"] == 2790
    assert quote["shipping_amount"] == 80
    assert quote["total"] == 2870
    assert quote["total_label"] == "$ 2.870"
    assert denied["error"] == "Product not found in this store"


def test_mcp_lists_shipping_tools(db):
    _seed(db, "tenant-a", "comfy", "COM-1", 1395, 80)
    listed = handle_mcp_request(
        StoreMcpService(db, "tenant-a"),
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    names = [tool["name"] for tool in listed["result"]["tools"]]
    assert "get_shipping_cost" in names
    assert "quote_order_total" in names
