"""Promo popup rows store title, comment, and photo."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.catalog import CatalogProduct
from app.models.license import TenantLicense
from app.models.platform_product import PlatformProduct
from app.models.promo_popup import PromoPopup
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.schemas.promo_popup import PromoPopupUpdate
from app.services.promo_popup_service import PromoPopupService, first_product_image


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed_store(db):
    db.add(PlatformProduct(id="ecommerce-b2c", name="Ecommerce"))
    tenant = Tenant(id="tenant-comfy", name="Comfy", slug="comfy", status="active")
    db.add(tenant)
    db.add(
        TenantLicense(
            tenant_id=tenant.id,
            platform_product_id="ecommerce-b2c",
            status="active",
        )
    )
    db.add(StoreSettings(tenant_id=tenant.id, promo_popup_messages=["✨ Mira {product}."]))
    db.add(
        CatalogProduct(
            id="prod-1",
            tenant_id=tenant.id,
            sku="ED-1",
            title="Edredón",
            status="active",
            images=["https://cdn.example/ed.jpg"],
        )
    )
    db.commit()
    return tenant


def test_first_product_image_reads_catalog_and_color_photos():
    product = CatalogProduct(images=[], color_images={"rojo": ["https://cdn.example/red.jpg"]})
    assert first_product_image(product) == "https://cdn.example/red.jpg"


def test_public_list_seeds_title_comment_and_photo():
    db = _session()
    tenant = _seed_store(db)
    service = PromoPopupService(db)
    first = service.list_public("comfy")
    assert len(first) == 1
    assert first[0].title == "Edredón"
    assert first[0].comment == "✨ Mira {product}."
    assert first[0].image_url == "https://cdn.example/ed.jpg"

    row = db.query(PromoPopup).filter(PromoPopup.tenant_id == tenant.id).one()
    service_admin = PromoPopupService(db, tenant_id=tenant.id)
    service_admin.update(
        row.id,
        PromoPopupUpdate(
            title="Edredón de algodón",
            comment="Descubre este producto.",
            image_url="https://cdn.example/new.jpg",
        ),
    )

    second = service.list_public("comfy")
    assert second[0].title == "Edredón"
    assert second[0].comment == "Descubre este producto."
    assert second[0].image_url == "https://cdn.example/ed.jpg"
    assert db.query(PromoPopup).count() == 1


def test_catalog_title_and_photo_refresh_the_popup_row():
    db = _session()
    tenant = _seed_store(db)
    service = PromoPopupService(db, tenant_id=tenant.id)
    service.list_public("comfy")
    product = db.query(CatalogProduct).filter(CatalogProduct.id == "prod-1").one()
    product.title = "Edredón de algodón"
    product.images = ["https://cdn.example/new.jpg"]
    db.commit()
    service.sync_from_catalog()
    row = db.query(PromoPopup).one()
    assert row.title == "Edredón de algodón"
    assert row.image_url == "https://cdn.example/new.jpg"


def test_inactive_product_hides_the_popup_without_deleting_it():
    db = _session()
    _seed_store(db)
    service = PromoPopupService(db, tenant_id="tenant-comfy")
    service.list_admin()
    product = db.query(CatalogProduct).filter(CatalogProduct.id == "prod-1").one()
    product.status = "inactive"
    db.commit()
    service.sync_from_catalog()
    assert service.list_public("comfy") == []
    assert db.query(PromoPopup).count() == 1
    assert db.query(PromoPopup).one().is_visible is False
