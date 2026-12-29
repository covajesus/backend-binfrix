"""Public DTOs for country payment catalogs."""

from pydantic import BaseModel


class PaymentCatalogItemOut(BaseModel):
    code: str
    name: str


class PaymentCatalogOut(BaseModel):
    country: str
    banks: list[PaymentCatalogItemOut]
    account_types: list[PaymentCatalogItemOut]
    identity_documents: list[PaymentCatalogItemOut]
    identity_label: str
