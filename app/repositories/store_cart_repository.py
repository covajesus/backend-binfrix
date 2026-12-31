"""Persistence for storefront carts."""

from sqlalchemy.orm import Session

from app.models.store_cart import StoreCart
from app.repositories.base import BaseRepository


class StoreCartRepository(BaseRepository[StoreCart]):
    """Tenant-scoped cart lookups for guests and signed-in customers."""

    model = StoreCart

    def __init__(self, db: Session, tenant_id: str | None = None):
        super().__init__(db, tenant_id)

    def get_by_cart_id(self, cart_id: str) -> StoreCart | None:
        if not cart_id:
            return None
        return self._base_query().filter(StoreCart.id == cart_id).first()

    def get_by_customer(self, customer_id: str) -> StoreCart | None:
        if not customer_id:
            return None
        return self._base_query().filter(StoreCart.customer_id == customer_id).first()

    def list_remindable(self) -> list[StoreCart]:
        """Return carts that belong to a signed-in customer or already have an email."""
        return (
            self.db.query(StoreCart)
            .filter(
                (StoreCart.customer_id.isnot(None)) | (StoreCart.customer_email != "")
            )
            .all()
        )
