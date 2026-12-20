"""DTOs for merchant custom storefront domains."""

from datetime import datetime

from pydantic import BaseModel, Field


class DnsRecordOut(BaseModel):
    type: str
    name: str
    host: str
    value: str


class StoreCustomDomainUpsert(BaseModel):
    hostname: str = Field(min_length=3, max_length=255)


class StoreCustomDomainOut(BaseModel):
    hostname: str = ""
    status: str = "none"
    cname_target: str
    storefront_url: str = ""
    dns_records: list[DnsRecordOut] = []
    last_error: str = ""
    verified_at: datetime | None = None
