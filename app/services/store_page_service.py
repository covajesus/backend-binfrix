"""Manage storefront pages and enforce a single home page per tenant."""

import re
import unicodedata

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.store_page import StorePage
from app.repositories.store_page_repository import StorePageRepository
from app.schemas.store_page import (
    PublicStorePageOut,
    StorePageCreate,
    StorePageLayoutSave,
    StorePageOut,
    StorePageSummary,
    StorePageUpdate,
)
from app.schemas.store_page_layout import PageBlock, StorePageLayoutOut, StorePageLayoutUpdate
from app.services.base import BaseService

MAX_PAGES = 50


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return slug[:120] or "page"


def parse_blocks(raw: list | None) -> list[PageBlock]:
    blocks: list[PageBlock] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        try:
            blocks.append(PageBlock.model_validate(item))
        except ValueError:
            continue
    return blocks


def ensure_unique_block_ids(blocks: list[PageBlock]) -> None:
    ids = [block.id for block in blocks]
    for block in blocks:
        ids.extend(child.id for child in block.children)
    if len(ids) != len(set(ids)):
        raise AppError("Each block must have a unique id", 400)


class StorePageService(BaseService):
    """Tenant-scoped storefront pages."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.repo = StorePageRepository(db, tenant_id)

    def list_pages(self) -> list[StorePageSummary]:
        self._ensure_home()
        return [self._summary(page) for page in self.repo.list()]

    def get_page(self, page_id: str) -> StorePageOut:
        return self._to_out(self._require(page_id))

    def create_page(self, payload: StorePageCreate) -> StorePageOut:
        self._ensure_home()
        if len(self.repo.list()) >= MAX_PAGES:
            raise AppError(f"A store can have at most {MAX_PAGES} pages", 400)
        page = StorePage(
            tenant_id=self.tenant_id,
            title=payload.title,
            slug=self._unique_slug(slugify(payload.title)),
            is_home=False,
            enabled=False,
            blocks=[],
        )
        self.repo.add(page)
        self.commit()
        self.db.refresh(page)
        return self._to_out(page)

    def update_page(self, page_id: str, payload: StorePageUpdate) -> StorePageOut:
        page = self._require(page_id)
        if payload.title is not None:
            page.title = payload.title
        if payload.is_home is True:
            page.is_home = True
            self.repo.clear_home(page.id)
        elif payload.is_home is False and page.is_home:
            raise AppError("Choose another page as home before removing this one", 400)
        self.commit()
        self.db.refresh(page)
        return self._to_out(page)

    def delete_page(self, page_id: str) -> None:
        page = self._require(page_id)
        pages = self.repo.list()
        if len(pages) <= 1:
            raise AppError("The store must keep at least one page", 400)
        was_home = page.is_home
        self.repo.delete(page)
        self.db.flush()
        if was_home:
            replacement = next((item for item in self.repo.list() if item.id != page.id), None)
            if replacement is not None:
                replacement.is_home = True
        self.commit()

    def save_page_layout(self, page_id: str, payload: StorePageLayoutSave) -> StorePageOut:
        ensure_unique_block_ids(payload.blocks)
        page = self._require(page_id)
        page.enabled = payload.enabled
        page.blocks = [block.model_dump() for block in payload.blocks]
        self.commit()
        self.db.refresh(page)
        return self._to_out(page)

    def get_home_layout(self) -> StorePageLayoutOut:
        page = self._ensure_home()
        return StorePageLayoutOut(enabled=bool(page.enabled), blocks=parse_blocks(page.blocks))

    def save_home_layout(self, payload: StorePageLayoutUpdate) -> StorePageLayoutOut:
        ensure_unique_block_ids(payload.blocks)
        page = self._ensure_home()
        page.enabled = payload.enabled
        page.blocks = [block.model_dump() for block in payload.blocks]
        self.commit()
        self.db.refresh(page)
        return StorePageLayoutOut(enabled=bool(page.enabled), blocks=parse_blocks(page.blocks))

    def get_public_home(self) -> StorePageLayoutOut:
        page = self._ensure_home()
        if not page.enabled:
            return StorePageLayoutOut(enabled=False, blocks=[])
        return StorePageLayoutOut(enabled=True, blocks=parse_blocks(page.blocks))

    def get_public_page(self, slug: str) -> PublicStorePageOut:
        page = self.repo.get_by_slug(slug)
        if page is None or not page.enabled:
            raise NotFoundError("Page not found")
        return PublicStorePageOut(
            title=page.title,
            slug=page.slug,
            is_home=bool(page.is_home),
            enabled=True,
            blocks=parse_blocks(page.blocks),
        )

    def _ensure_home(self) -> StorePage:
        """Create the initial Home page, importing the previously saved layout."""
        pages = self.repo.list()
        home = next((page for page in pages if page.is_home), None)
        if home is not None:
            return home
        if pages:
            pages[0].is_home = True
            self.commit()
            return pages[0]

        legacy = self.repo.legacy_layout()
        page = StorePage(
            tenant_id=self.tenant_id,
            title="Home",
            slug="home",
            is_home=True,
            enabled=bool(legacy.enabled) if legacy else False,
            blocks=list(legacy.blocks or []) if legacy else [],
        )
        self.repo.add(page)
        self.commit()
        self.db.refresh(page)
        return page

    def _require(self, page_id: str) -> StorePage:
        self._ensure_home()
        page = self.repo.get(page_id)
        if page is None:
            raise NotFoundError("Page not found")
        return page

    def _unique_slug(self, base: str) -> str:
        slug = base
        suffix = 2
        while self.repo.get_by_slug(slug) is not None:
            slug = f"{base}-{suffix}"
            suffix += 1
        return slug

    def _path(self, page: StorePage) -> str:
        return "/" if page.is_home else f"/pages/{page.slug}"

    def _summary(self, page: StorePage) -> StorePageSummary:
        return StorePageSummary(
            id=page.id,
            title=page.title,
            slug=page.slug,
            is_home=bool(page.is_home),
            enabled=bool(page.enabled),
            path=self._path(page),
            created_at=page.created_at,
            updated_at=page.updated_at,
        )

    def _to_out(self, page: StorePage) -> StorePageOut:
        return StorePageOut(
            **self._summary(page).model_dump(),
            blocks=parse_blocks(page.blocks),
        )
