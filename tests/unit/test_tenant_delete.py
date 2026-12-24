"""Unit tests for platform-admin tenant/user hard deletion."""

from datetime import date

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  # register every table on the metadata
from app.core.exceptions import AppError
from app.db.base import Base
from app.models.category import Category
from app.models.license import TenantLicense
from app.models.platform_product import PlatformProduct
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant, TenantMembership
from app.models.user import User
from app.services.tenant_service import TenantService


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


def _seed(db):
    actor = User(
        email="admin@binfrix.com",
        password_hash="x",
        name="Administrador",
        is_superadmin=True,
    )
    target = User(
        email="cliente1@binfrix.com",
        password_hash="x",
        name="Cliente Uno",
    )
    tenant_a = Tenant(name="Tienda Demo", slug="tienda-demo")
    tenant_b = Tenant(name="Otra Tienda", slug="otra-tienda")
    db.add_all([actor, target, tenant_a, tenant_b])
    db.flush()
    db.add_all(
        [
            TenantMembership(tenant_id=tenant_a.id, user_id=target.id, role="staff"),
            TenantMembership(tenant_id=tenant_b.id, user_id=actor.id, role="admin"),
            StoreSettings(tenant_id=tenant_a.id),
            StoreSettings(tenant_id=tenant_b.id),
            Category(tenant_id=tenant_a.id, name="Demo", created_at=date.today()),
            Category(tenant_id=tenant_b.id, name="Real", created_at=date.today()),
            PlatformProduct(id="ecommerce-b2c", name="Ecommerce B2C"),
            TenantLicense(tenant_id=tenant_a.id, platform_product_id="ecommerce-b2c"),
            TenantLicense(tenant_id=tenant_b.id, platform_product_id="ecommerce-b2c"),
        ]
    )
    db.commit()
    return actor, target, tenant_a, tenant_b


def test_delete_tenant_removes_tree_and_keeps_other_tenants(db):
    _actor, _target, tenant_a, tenant_b = _seed(db)
    service = TenantService(db)

    service.delete_tenant(tenant_a.id)

    assert db.query(Tenant).filter(Tenant.id == tenant_a.id).first() is None
    assert db.query(Tenant).filter(Tenant.id == tenant_b.id).first() is not None
    assert db.query(StoreSettings).filter_by(tenant_id=tenant_a.id).count() == 0
    assert db.query(Category).filter_by(tenant_id=tenant_a.id).count() == 0
    assert db.query(TenantLicense).filter_by(tenant_id=tenant_a.id).count() == 0
    assert db.query(TenantMembership).filter_by(tenant_id=tenant_a.id).count() == 0
    assert db.query(StoreSettings).filter_by(tenant_id=tenant_b.id).count() == 1
    assert db.query(Category).filter_by(tenant_id=tenant_b.id).count() == 1


def test_delete_user_after_tenant_removal(db):
    actor, target, tenant_a, _tenant_b = _seed(db)
    service = TenantService(db)

    service.delete_tenant(tenant_a.slug)
    service.delete_user(actor, target.id)

    assert db.query(User).filter(User.id == target.id).first() is None


def test_delete_user_blocked_with_memberships(db):
    actor, target, _tenant_a, _tenant_b = _seed(db)
    service = TenantService(db)

    with pytest.raises(AppError):
        service.delete_user(actor, target.id)


def test_delete_last_tenant_blocked(db):
    actor, target, tenant_a, tenant_b = _seed(db)
    service = TenantService(db)
    service.delete_tenant(tenant_a.id)
    service.delete_user(actor, target.id)

    with pytest.raises(AppError):
        service.delete_tenant(tenant_b.id)


def test_delete_self_blocked(db):
    actor, _target, _tenant_a, _tenant_b = _seed(db)
    service = TenantService(db)

    with pytest.raises(AppError):
        service.delete_user(actor, actor.id)
