"""Read country payment catalogs from the database."""

from sqlalchemy.orm import Session

from app.models.payment_catalog import PaymentAccountType, PaymentBank, PaymentIdentityDocument


class PaymentCatalogRepository:
    """Lists active transfer catalog rows for one country."""

    def __init__(self, db: Session):
        self.db = db

    def list_banks(self, country_code: str) -> list[PaymentBank]:
        return (
            self.db.query(PaymentBank)
            .filter(
                PaymentBank.country_code == country_code,
                PaymentBank.is_active.is_(True),
            )
            .order_by(PaymentBank.sort_order.asc(), PaymentBank.name.asc())
            .all()
        )

    def list_account_types(self, country_code: str) -> list[PaymentAccountType]:
        return (
            self.db.query(PaymentAccountType)
            .filter(
                PaymentAccountType.country_code == country_code,
                PaymentAccountType.is_active.is_(True),
            )
            .order_by(PaymentAccountType.sort_order.asc(), PaymentAccountType.name.asc())
            .all()
        )

    def list_identity_documents(self, country_code: str) -> list[PaymentIdentityDocument]:
        return (
            self.db.query(PaymentIdentityDocument)
            .filter(
                PaymentIdentityDocument.country_code == country_code,
                PaymentIdentityDocument.is_active.is_(True),
            )
            .order_by(PaymentIdentityDocument.sort_order.asc(), PaymentIdentityDocument.name.asc())
            .all()
        )
