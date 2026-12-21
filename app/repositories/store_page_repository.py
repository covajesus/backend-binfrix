"""Persistence for tenant storefront pages."""

from sqlalchemy.orm import Session

from app.models.store_page import StorePage
from app.models.store_page_layout import StorePageLayout


class StorePageRepository:
    """Reads and writes the editable pages of one tenant."""

    def __init__(self, db: Session, tenant_id: str):
        self.db = db
        self.tenant_id = tenant_id

    def list(self) -> list[StorePage]:
        return (
            self.db.query(StorePage)
            .filter(StorePage.tenant_id == self.tenant_id)
            .order_by(StorePage.is_home.desc(), StorePage.created_at.asc())
            .all()
        )

    def get(self, page_id: str) -> StorePage | None:
        return (
            self.db.query(StorePage)
            .filter(StorePage.tenant_id == self.tenant_id, StorePage.id == page_id)
            .first()
        )

    def get_by_slug(self, slug: str) -> StorePage | None:
        return (
            self.db.query(StorePage)
            .filter(StorePage.tenant_id == self.tenant_id, StorePage.slug == slug)
            .first()
        )

    def get_home(self) -> StorePage | None:
        return (
            self.db.query(StorePage)
            .filter(StorePage.tenant_id == self.tenant_id, StorePage.is_home.is_(True))
            .first()
        )

    def legacy_layout(self) -> StorePageLayout | None:
        return (
            self.db.query(StorePageLayout)
            .filter(StorePageLayout.tenant_id == self.tenant_id)
            .first()
        )

    def add(self, page: StorePage) -> StorePage:
        self.db.add(page)
        return page

    def delete(self, page: StorePage) -> None:
        self.db.delete(page)

    def clear_home(self, except_id: str) -> None:
        (
            self.db.query(StorePage)
            .filter(
                StorePage.tenant_id == self.tenant_id,
                StorePage.id != except_id,
                StorePage.is_home.is_(True),
            )
            .update({StorePage.is_home: False}, synchronize_session=False)
        )
