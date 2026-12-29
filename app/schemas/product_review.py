"""DTOs for store product reviews and imported historical reviews."""

from datetime import datetime

from pydantic import BaseModel, Field


REVIEW_STATUS_PENDING = 0
REVIEW_STATUS_APPROVED = 1
REVIEW_STATUS_REJECTED = 2
ALLOWED_REVIEW_STATUSES = (
    REVIEW_STATUS_PENDING,
    REVIEW_STATUS_APPROVED,
    REVIEW_STATUS_REJECTED,
)


class ProductReviewCreate(BaseModel):
    rating: int = Field(default=5, ge=1, le=5)
    comment: str = Field(min_length=3, max_length=1200)


class ProductReviewOut(BaseModel):
    id: str
    product_id: str
    customer_id: str | None = None
    customer_name: str
    rating: int
    comment: str
    created_at: datetime
    is_demo: bool = False
    status_id: int = 1

    model_config = {"from_attributes": True}


class ProductReviewsResponse(BaseModel):
    reviews: list[ProductReviewOut] = Field(default_factory=list)
    can_review: bool = False
    reason: str = ""


class ProductReviewSummaryOut(BaseModel):
    """Public average rating for one catalog product."""

    product_id: str
    rating_average: float = 0
    review_count: int = 0


class ProductReviewAdminOut(BaseModel):
    """Admin row for one store review or one imported historical review."""

    id: str
    kind: str
    product_id: str
    product_title: str = ""
    customer_id: str | None = None
    author_name: str
    rating: int
    comment: str
    status_id: int
    is_visible: bool
    is_demo: bool
    testing_status_id: int = 0
    created_at: datetime


class ProductReviewVisibilityUpdate(BaseModel):
    """Admin-only visibility and moderation patch. Review text is not accepted."""

    status_id: int | None = None
    is_visible: bool | None = None
