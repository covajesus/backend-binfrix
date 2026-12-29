"""Public catalog of banks, account types, and identity documents by country."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.payment_catalog import PaymentCatalogOut
from app.services.payment_catalog_service import PaymentCatalogService

router = APIRouter(prefix="/payment-catalog", tags=["payment-catalog"])


@router.get("", response_model=PaymentCatalogOut)
def get_payment_catalog(
    country: str = Query(default="CL", min_length=2, max_length=5),
    db: Session = Depends(get_db),
) -> PaymentCatalogOut:
    """Return transfer setup options allowed in the given operating country."""
    return PaymentCatalogService(db).get_catalog(country)
