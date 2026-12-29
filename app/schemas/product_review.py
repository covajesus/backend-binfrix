"""DTOs for verified-buyer product reviews and labeled demonstration examples."""

from datetime import datetime

from pydantic import BaseModel, Field


ALLOWED_REVIEW_STATUSES = ("pending", "approved", "rejected")


class ProductReviewCreate(BaseModel):
    rating: int = Field(default=5, ge=1, le=5)
    comment: str = Field(min_length=3, max_length=1200)


class ProductReviewOut(BaseModel):
    id: str
    product_id: str
    customer_name: str
    rating: int
    comment: str
    created_at: datetime
    is_demo: bool = False
    status: str = "approved"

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
    """Admin row for one authentic review or one demonstration example."""

    id: str
    kind: str
    product_id: str
    product_title: str = ""
    author_name: str
    rating: int
    comment: str
    status: str
    is_visible: bool
    is_demo: bool
    testing_status_id: int = 0
    created_at: datetime


class ProductReviewVisibilityUpdate(BaseModel):
    """Admin-only visibility and moderation patch. Review text is not accepted."""

    status: str | None = None
    is_visible: bool | None = None
