"""Persistence for tenant storefront page layouts."""

from sqlalchemy.orm import Session

from app.models.store_page_layout import StorePageLayout


class StorePageLayoutRepository:
    """Reads and writes the home-page layout of one tenant."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def get(self) -> StorePageLayout | None:
        return (
            self.db.query(StorePageLayout)
            .filter(StorePageLayout.tenant_id == self.tenant_id)
            .first()
        )

    def add(self, row: StorePageLayout) -> StorePageLayout:
        self.db.add(row)
        return row
