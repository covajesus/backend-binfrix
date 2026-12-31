"""Public cart contracts for the storefront."""

from pydantic import BaseModel, Field


class StoreCartItemIn(BaseModel):
    key: str = ""
    product_id: str = Field(alias="productId", default="")
    sku: str = ""
    name: str = ""
    subtitle: str = ""
    image: str = ""
    price: int = 0
    size: str = ""
    quantity: int = Field(default=1, ge=1, le=99)

    model_config = {"populate_by_name": True}


class StoreCartUpdate(BaseModel):
    cart_id: str = ""
    customer_email: str = ""
    customer_name: str = ""
    items: list[StoreCartItemIn] = Field(default_factory=list)


class StoreCartOut(BaseModel):
    cart_id: str
    customer_email: str = ""
    customer_name: str = ""
    items: list[dict] = Field(default_factory=list)
