"""Public and admin contracts for catalog promo popups."""

from datetime import datetime

from pydantic import BaseModel, Field


class PromoPopupPublicOut(BaseModel):
    """Visible popup payload with title, comment, and photo."""

    id: str
    product_id: str
    title: str
    comment: str
    image_url: str


class PromoPopupAdminOut(BaseModel):
    """Admin row for one stored promo popup."""

    id: str
    product_id: str
    title: str
    comment: str
    image_url: str
    is_visible: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PromoPopupUpdate(BaseModel):
    """Partial update for title, comment, photo, visibility, or display order."""

    title: str | None = Field(default=None, max_length=255)
    comment: str | None = Field(default=None, max_length=280)
    image_url: str | None = Field(default=None, max_length=2000)
    is_visible: bool | None = None
    sort_order: int | None = None
