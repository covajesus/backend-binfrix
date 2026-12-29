"""Country payment catalogs stay limited to allowed banks and account types."""

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.db.payment_catalog_seed import seed_payment_catalog
from app.services.payment_catalog_service import PaymentCatalogService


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
    seed_payment_catalog(session)
    yield session
    session.close()
    Base.metadata.drop_all(engine)


def test_honduras_catalog_has_local_account_types_and_dni(db):
    catalog = PaymentCatalogService(db).get_catalog("HN")
    bank_names = [item.name for item in catalog.banks]
    account_names = [item.name for item in catalog.account_types]
    assert catalog.country == "HN"
    assert "Banco Atlántida" in bank_names
    assert "BAC Credomatic" in bank_names
    assert account_names == ["Cuenta de ahorro", "Cuenta de cheques"]
    assert catalog.identity_label == "Tarjeta de identidad (DNI)"


def test_identity_labels_match_each_country(db):
    service = PaymentCatalogService(db)
    assert service.get_catalog("CL").identity_label == "RUT"
    assert service.get_catalog("VE").identity_label == "Cédula de identidad"
    assert service.get_catalog("CO").identity_label == "Cédula de ciudadanía"
    assert "Cuenta RUT" in [item.name for item in service.get_catalog("CL").account_types]
