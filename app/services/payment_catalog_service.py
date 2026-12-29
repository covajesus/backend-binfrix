"""Country catalogs used by admin transfer setup and public checkout labels."""

from sqlalchemy.orm import Session

from app.repositories.payment_catalog_repository import PaymentCatalogRepository
from app.schemas.payment_catalog import PaymentCatalogItemOut, PaymentCatalogOut
from app.schemas.store_settings import ALLOWED_PAYMENT_COUNTRIES


class PaymentCatalogService:
    """Returns banks, account types, and identity documents for a payment country."""

    def __init__(self, db: Session):
        self.repo = PaymentCatalogRepository(db)

    def get_catalog(self, country: str) -> PaymentCatalogOut:
        code = (country or "").strip().upper()
        if code not in ALLOWED_PAYMENT_COUNTRIES:
            code = "CL"
        banks = [
            PaymentCatalogItemOut(code=row.code, name=row.name)
            for row in self.repo.list_banks(code)
        ]
        account_types = [
            PaymentCatalogItemOut(code=row.code, name=row.name)
            for row in self.repo.list_account_types(code)
        ]
        documents = [
            PaymentCatalogItemOut(code=row.code, name=row.name)
            for row in self.repo.list_identity_documents(code)
        ]
        identity_label = documents[0].name if documents else "Identificación"
        return PaymentCatalogOut(
            country=code,
            banks=banks,
            account_types=account_types,
            identity_documents=documents,
            identity_label=identity_label,
        )
