"""DTOs for verified-buyer product reviews."""

from datetime import datetime

from pydantic import BaseModel, Field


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
