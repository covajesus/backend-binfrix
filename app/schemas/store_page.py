"""DTOs for editable storefront pages."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.schemas.store_page_layout import PageBlock


class StorePageCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title is required")
        return cleaned


class StorePageUpdate(BaseModel):
    """Partial update for page metadata and the home flag."""

    title: str | None = Field(default=None, min_length=1, max_length=120)
    is_home: bool | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title is required")
        return cleaned


class StorePageLayoutSave(BaseModel):
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list, max_length=40)


class StorePageSummary(BaseModel):
    id: str
    title: str
    slug: str
    is_home: bool
    enabled: bool
    path: str
    created_at: datetime
    updated_at: datetime


class StorePageOut(StorePageSummary):
    blocks: list[PageBlock] = Field(default_factory=list)


class PublicStorePageOut(BaseModel):
    title: str = ""
    slug: str = ""
    is_home: bool = False
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list)
