"""License account, payment proof, and store availability contracts."""

from datetime import date, datetime

from pydantic import BaseModel, Field


class LicenseLineOut(BaseModel):
    id: str
    product_id: str
    product_name: str
    status: str
    ends_at: date | None = None
    days_remaining: int | None = None
    monthly_amount: int = 0
    monthly_amount_label: str = ""
    phase: str


class LicenseProofOut(BaseModel):
    id: str
    tenant_id: str
    client_name: str = ""
    purpose: str
    amount: int
    amount_label: str = ""
    currency: str
    file_url: str
    status: str
    notes: str = ""
    created_at: datetime | None = None
    reviewed_at: datetime | None = None


class LicenseAccountOut(BaseModel):
    phase: str
    admin_locked: bool
    store_closed: bool
    grace_days_left: int = 0
    days_remaining: int | None = None
    ends_at: date | None = None
    expired_message: str = ""
    lock_message: str = ""
    debt_amount: int = 0
    debt_label: str = ""
    deactivation_amount: int = 0
    deactivation_label: str = ""
    currency: str = "CLP"
    deactivation_status: str = "none"
    user_limit: int = 1
    licenses: list[LicenseLineOut] = Field(default_factory=list)
    proofs: list[LicenseProofOut] = Field(default_factory=list)


class StoreAvailabilityOut(BaseModel):
    closed: bool
    reason: str = ""
    title: str = ""
    message: str = ""
    store_name: str = ""


class LicenseProofReview(BaseModel):
    status: str
    notes: str = ""
