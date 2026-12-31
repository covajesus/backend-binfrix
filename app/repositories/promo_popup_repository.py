"""Tenant-scoped persistence for promo popup rows."""

from sqlalchemy.orm import Session

from app.models.catalog import CatalogProduct
from app.models.promo_popup import PromoPopup
from app.models.store_settings import StoreSettings
from app.repositories.base import BaseRepository


class PromoPopupRepository(BaseRepository[PromoPopup]):
    """Reads and writes promo popups for one tenant."""

    model = PromoPopup

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db, tenant_id)

    def list_ordered(self) -> list[PromoPopup]:
        return self.list_all(order_by=(PromoPopup.sort_order, PromoPopup.title))

    def list_visible(self) -> list[PromoPopup]:
        return (
            self._base_query()
            .filter(PromoPopup.is_visible.is_(True))
            .order_by(PromoPopup.sort_order, PromoPopup.title)
            .all()
        )

    def get_by_product(self, product_id: str) -> PromoPopup | None:
        return self._base_query().filter(PromoPopup.product_id == product_id).first()

    def list_active_products(self) -> list[CatalogProduct]:
        return (
            self.db.query(CatalogProduct)
            .filter(
                CatalogProduct.tenant_id == self.tenant_id,
                CatalogProduct.status == "active",
            )
            .order_by(CatalogProduct.title)
            .all()
        )

    def list_products(self) -> list[CatalogProduct]:
        """Return every catalog product for this tenant, including inactive rows."""
        return (
            self.db.query(CatalogProduct)
            .filter(CatalogProduct.tenant_id == self.tenant_id)
            .order_by(CatalogProduct.title)
            .all()
        )

    def settings_row(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def save(self) -> None:
        self.db.commit()
