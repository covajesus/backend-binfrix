"""Read and save the home-page layout through the storefront pages."""

from sqlalchemy.orm import Session

from app.schemas.store_page_layout import StorePageLayoutOut, StorePageLayoutUpdate
from app.services.base import BaseService
from app.services.store_page_service import StorePageService


class StorePageLayoutService(BaseService):
    """Compatibility layer for the original single home-page layout endpoint."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.pages = StorePageService(db, tenant_id)

    def get_layout(self) -> StorePageLayoutOut:
        return self.pages.get_home_layout()

    def get_public_layout(self) -> StorePageLayoutOut:
        return self.pages.get_public_home()

    def save_layout(self, payload: StorePageLayoutUpdate) -> StorePageLayoutOut:
        return self.pages.save_home_layout(payload)
