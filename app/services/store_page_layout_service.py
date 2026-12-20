"""Read and save the drag-and-drop home-page layout of a storefront."""

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.models.store_page_layout import StorePageLayout
from app.repositories.store_page_layout_repository import StorePageLayoutRepository
from app.schemas.store_page_layout import PageBlock, StorePageLayoutOut, StorePageLayoutUpdate
from app.services.base import BaseService


def default_blocks() -> list[PageBlock]:
    """Start a custom layout with the active storefront template as its base."""
    return [PageBlock(id="template-base", type="template", props={})]


class StorePageLayoutService(BaseService):
    """Tenant-scoped home-page layout."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.repo = StorePageLayoutRepository(db, tenant_id)

    def get_layout(self) -> StorePageLayoutOut:
        row = self.repo.get()
        if row is None:
            return StorePageLayoutOut(enabled=False, blocks=default_blocks())
        return self._to_out(row)

    def get_public_layout(self) -> StorePageLayoutOut:
        layout = self.get_layout()
        if not layout.enabled:
            return StorePageLayoutOut(enabled=False, blocks=[])
        return layout

    def save_layout(self, payload: StorePageLayoutUpdate) -> StorePageLayoutOut:
        ids = [block.id for block in payload.blocks]
        if len(ids) != len(set(ids)):
            raise AppError("Each block must have a unique id", 400)

        row = self.repo.get()
        if row is None:
            row = StorePageLayout(tenant_id=self.tenant_id, enabled=payload.enabled, blocks=[])
            self.repo.add(row)

        row.enabled = payload.enabled
        row.blocks = [block.model_dump() for block in payload.blocks]
        self.commit()
        self.db.refresh(row)
        return self._to_out(row)

    def _to_out(self, row: StorePageLayout) -> StorePageLayoutOut:
        blocks: list[PageBlock] = []
        for item in row.blocks or []:
            if not isinstance(item, dict):
                continue
            try:
                blocks.append(PageBlock.model_validate(item))
            except ValueError:
                continue
        if not blocks and not row.enabled:
            blocks = default_blocks()
        return StorePageLayoutOut(enabled=bool(row.enabled), blocks=blocks)
