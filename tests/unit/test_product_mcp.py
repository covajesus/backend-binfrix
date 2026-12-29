"""Tenant isolation for the product catalog MCP and DeepSeek bot gate."""

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.services.product_catalog_mcp_service import ProductCatalogMcpService, whatsapp_bot_ready
from app.services.product_mcp_protocol import handle_mcp_request
from app.services.store_settings_service import StoreSettingsService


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


def _seed_store(db, tenant_id: str, slug: str, title: str, sku: str) -> None:
    db.add(Tenant(id=tenant_id, name=slug, slug=slug))
    db.flush()
    db.add(
        StoreSettings(
            tenant_id=tenant_id,
            store_url=f"https://{slug}.example",
            deepseek_api_key=f"key-{slug}",
            product_mcp_token=f"mcp-{slug}",
        )
    )
    db.add(
        CatalogProduct(
            tenant_id=tenant_id,
            sku=sku,
            title=title,
            description=title,
            category="Ropa",
            status="active",
            price=1395,
            stock=4,
        )
    )
    db.commit()


def test_search_returns_only_the_current_tenant_products(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Comfy", "COM-1")
    _seed_store(db, "tenant-b", "otra", "Edredon Otra", "OTR-1")

    result = ProductCatalogMcpService(db, "tenant-a").search_products("Edredon")

    titles = [item["title"] for item in result["products"]]
    assert titles == ["Edredon Comfy"]
    assert result["products"][0]["url"] == "https://comfy.example/product/" + result["products"][0]["id"]


def test_offer_from_regular_price_note_and_formatted_label(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Delgado", "COM-OFFER")
    product = db.query(CatalogProduct).filter(CatalogProduct.sku == "COM-OFFER").one()
    product.price = 1395
    product.compare_at_price = 0
    product.description = "Set de 3 piezas.\nPrecio regular: L 1,800."
    settings = db.query(StoreSettings).filter(StoreSettings.tenant_id == "tenant-a").one()
    settings.google_shopping_currency = "HNL"
    db.commit()

    offers = ProductCatalogMcpService(db, "tenant-a").list_offers()
    search = ProductCatalogMcpService(db, "tenant-a").search_products("Hay ofertas?")

    assert offers["count"] == 1
    assert offers["products"][0]["on_sale"] is True
    assert offers["products"][0]["compare_at_price"] == 1800
    assert offers["products"][0]["price_label"].endswith("1.395")
    assert " " in offers["products"][0]["price_label"]
    assert offers["products"][0]["compare_at_price_label"].endswith("1.800")
    assert search["count"] == 1


def test_variable_product_exposes_size_prices(db):
    _seed_store(db, "tenant-a", "comfy", "Sabana", "SAB-1")
    product = db.query(CatalogProduct).filter(CatalogProduct.sku == "SAB-1").one()
    product.product_type = "size"
    product.price = 0
    product.variants = [
        {"size": "Queen", "price": 1200, "stock": 2},
        {"size": "King", "price": 1500, "stock": 1},
    ]
    db.commit()

    detail = ProductCatalogMcpService(db, "tenant-a").get_product(sku="SAB-1")["product"]

    assert detail["price_varies"] is True
    assert detail["price"] is None
    assert {item["size"]: item["price"] for item in detail["variants"]} == {
        "Queen": 1200,
        "King": 1500,
    }


def test_product_images_stay_inside_the_current_tenant(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Comfy", "COM-1")
    _seed_store(db, "tenant-b", "otra", "Edredon Otra", "OTR-1")
    product = db.query(CatalogProduct).filter(CatalogProduct.sku == "COM-1").one()
    product.images = ["https://cdn.example/comfy.jpg"]
    other = db.query(CatalogProduct).filter(CatalogProduct.sku == "OTR-1").one()
    other.images = ["https://cdn.example/otra.jpg"]
    db.commit()

    result = ProductCatalogMcpService(db, "tenant-a").get_product_images(sku="COM-1")
    denied = ProductCatalogMcpService(db, "tenant-a").get_product_images(sku="OTR-1")

    assert result["images"] == ["https://cdn.example/comfy.jpg"]
    assert denied["error"] == "Product not found in this store"


def test_get_product_rejects_another_tenant_sku(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Comfy", "COM-1")
    _seed_store(db, "tenant-b", "otra", "Edredon Otra", "OTR-1")

    result = ProductCatalogMcpService(db, "tenant-a").get_product(sku="OTR-1")

    assert result["error"] == "Product not found in this store"


def test_mcp_tools_call_stays_inside_the_token_tenant(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Comfy", "COM-1")
    _seed_store(db, "tenant-b", "otra", "Edredon Otra", "OTR-1")
    service = ProductCatalogMcpService(db, "tenant-a")

    response = handle_mcp_request(
        service,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search_products", "arguments": {"query": "Edredon"}},
        },
    )

    text = response["result"]["content"][0]["text"]
    assert "Edredon Comfy" in text
    assert "Edredon Otra" not in text


def test_bot_requires_this_tenant_deepseek_key():
    row = StoreSettings(
        tenant_id="tenant-a",
        whatsapp_cloud_enabled=True,
        whatsapp_phone_number_id="104",
        whatsapp_meta_access_token="meta",
        whatsapp_verify_token="verify",
        whatsapp_bot_enabled=False,
        deepseek_api_key="",
    )
    assert whatsapp_bot_ready(row) is False
    row.deepseek_api_key = "tenant-key"
    assert whatsapp_bot_ready(row) is True


def test_admin_settings_return_this_tenant_deepseek_key(db):
    _seed_store(db, "tenant-a", "comfy", "Edredon Comfy", "COM-1")
    _seed_store(db, "tenant-b", "otra", "Edredon Otra", "OTR-1")
    admin = StoreSettingsService(db, tenant_id="tenant-a").get_settings()
    public = StoreSettingsService(db, tenant_id="tenant-a").get_or_create_public("tenant-a")
    assert admin.deepseek_api_key == "key-comfy"
    assert admin.deepseek_api_key_configured is True
    assert not hasattr(public, "deepseek_api_key")
