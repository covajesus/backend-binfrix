"""Platform product CRUD and license payment-proof deletion."""

from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.core.exceptions import AppError, ConflictError
from app.db.base import Base
from app.models.license import TenantLicense
from app.models.license_account import LicensePaymentProof
from app.models.platform_product import PlatformProduct
from app.models.tenant import Tenant
from app.schemas.license import PlatformProductCreate, PlatformProductUpdate
from app.services.admin_service import PlatformAdminService
from app.services.license_account_service import LicenseAccountService


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_platform_product_crud_and_license_guard():
    db = _session()
    service = PlatformAdminService(db)
    created = service.create_platform_product(
        PlatformProductCreate(name="Landing", monthly_amount=9000, description="Sitio")
    )
    assert created.id == "landing"
    assert created.monthly_amount == 9000

    updated = service.update_platform_product(
        created.id,
        PlatformProductUpdate(monthly_amount=12000, is_active=False),
    )
    assert updated.monthly_amount == 12000
    assert updated.is_active is False
    assert service.list_platform_products() == []
    assert len(service.list_platform_products(include_inactive=True)) == 1

    tenant = Tenant(id="tenant-1", name="Demo", slug="demo", status="active")
    db.add(tenant)
    db.add(
        TenantLicense(
            tenant_id=tenant.id,
            platform_product_id=created.id,
            status="active",
            ends_at=date.today() + timedelta(days=10),
        )
    )
    db.commit()
    try:
        service.delete_platform_product(created.id)
        raise AssertionError("product with licenses should stay")
    except ConflictError:
        pass

    db.query(TenantLicense).delete()
    db.commit()
    service.delete_platform_product(created.id)
    assert db.get(PlatformProduct, created.id) is None


def test_delete_pending_payment_proof():
    db = _session()
    db.add(Tenant(id="tenant-1", name="Demo", slug="demo", status="active"))
    proof = LicensePaymentProof(
        id="proof-1",
        tenant_id="tenant-1",
        purpose="renewal",
        amount=1000,
        file_url="/files/proof.pdf",
        status="pending",
    )
    db.add(proof)
    db.commit()
    LicenseAccountService(db).delete_proof("proof-1")
    assert db.get(LicensePaymentProof, "proof-1") is None

    approved = LicensePaymentProof(
        id="proof-2",
        tenant_id="tenant-1",
        purpose="renewal",
        amount=1000,
        file_url="/files/proof.pdf",
        status="approved",
    )
    db.add(approved)
    db.commit()
    try:
        LicenseAccountService(db).delete_proof("proof-2")
        raise AssertionError("approved proof should stay")
    except AppError:
        pass
