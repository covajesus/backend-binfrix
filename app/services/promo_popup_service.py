"""Create, list, and update catalog promo popups stored per tenant."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFoundError
from app.models.catalog import CatalogProduct
from app.models.promo_popup import PromoPopup
from app.models.tenant import Tenant
from app.repositories.promo_popup_repository import PromoPopupRepository
from app.schemas.promo_popup import PromoPopupAdminOut, PromoPopupPublicOut, PromoPopupUpdate
from app.schemas.store_settings import DEFAULT_PROMO_POPUP_MESSAGES
from app.services.base import BaseService
from app.services.store_service import StoreService


def first_product_image(product: CatalogProduct) -> str:
    """Return the first catalog or color image URL for a product."""
    images = product.images if isinstance(product.images, list) else []
    for item in images:
        url = str(item or "").strip()
        if url:
            return url
    colors = product.color_images if isinstance(product.color_images, dict) else {}
    for group in colors.values():
        rows = group if isinstance(group, list) else [group]
        for item in rows:
            url = str(item or "").strip()
            if url:
                return url
    return ""


def promo_comments(raw) -> list[str]:
    """Return configured promotional comments, or the default catalog comments."""
    rows = raw if isinstance(raw, list) else []
    comments = [str(item).strip() for item in rows if str(item).strip()]
    return comments or list(DEFAULT_PROMO_POPUP_MESSAGES)


class PromoPopupService(BaseService):
    """Keeps one popup row per active catalog product and never deletes existing rows."""

    def __init__(self, db: Session, tenant_id: str | None = None):
        super().__init__(db)
        self.tenant_id = tenant_id

    def list_public(self, tenant_slug: str) -> list[PromoPopupPublicOut]:
        """Return visible popups that already have a title, a comment, and a photo."""
        tenant = StoreService(self.db)._get_public_tenant(tenant_slug)
        repo = PromoPopupRepository(self.db, tenant.id)
        self.sync_from_catalog(repo)
        return [
            PromoPopupPublicOut(
                id=row.id,
                product_id=row.product_id,
                title=row.title,
                comment=row.comment,
                image_url=row.image_url,
            )
            for row in repo.list_visible()
            if row.title and row.comment and row.image_url
        ]

    def list_admin(self) -> list[PromoPopupAdminOut]:
        repo = self._repo()
        self.sync_from_catalog(repo)
        return [PromoPopupAdminOut.model_validate(row) for row in repo.list_ordered()]

    def update(self, popup_id: str, payload: PromoPopupUpdate) -> PromoPopupAdminOut:
        repo = self._repo()
        row = repo.get_by_id(popup_id)
        data = payload.model_dump(exclude_unset=True)
        if "title" in data:
            title = str(data["title"] or "").strip()
            if len(title) < 2:
                raise AppError("El título del popup es demasiado corto.")
            row.title = title[:255]
        if "comment" in data:
            comment = str(data["comment"] or "").strip()
            if len(comment) < 3:
                raise AppError("El comentario del popup es demasiado corto.")
            row.comment = comment[:280]
        if "image_url" in data:
            image_url = str(data["image_url"] or "").strip()
            if not image_url:
                raise AppError("El popup necesita una foto.")
            row.image_url = image_url[:2000]
        if "is_visible" in data and data["is_visible"] is not None:
            row.is_visible = bool(data["is_visible"])
        if "sort_order" in data and data["sort_order"] is not None:
            row.sort_order = int(data["sort_order"])
        repo.save()
        self.db.refresh(row)
        return PromoPopupAdminOut.model_validate(row)

    def _repo(self) -> PromoPopupRepository:
        if not self.tenant_id:
            raise NotFoundError("Tenant requerido")
        return PromoPopupRepository(self.db, self.tenant_id)

    def sync_from_catalog(self, repo: PromoPopupRepository | None = None) -> None:
        """Refresh popup title and photo from the current catalog. Comments stay unchanged."""
        target = repo or self._repo()
        settings = target.settings_row()
        comments = promo_comments(getattr(settings, "promo_popup_messages", None))
        existing = {row.product_id: row for row in target.list_ordered()}
        changed = False
        next_order = max((row.sort_order for row in existing.values()), default=-1) + 1
        for index, product in enumerate(target.list_products()):
            image_url = first_product_image(product)
            title = (product.title or "").strip()
            eligible = product.status == "active" and bool(title) and bool(image_url)
            row = existing.get(product.id)
            if not eligible:
                if row is not None and row.is_visible:
                    row.is_visible = False
                    changed = True
                continue
            if row is None:
                target.db.add(
                    PromoPopup(
                        tenant_id=target.tenant_id,
                        product_id=product.id,
                        title=title[:255],
                        comment=comments[index % len(comments)][:280],
                        image_url=image_url,
                        is_visible=True,
                        sort_order=next_order,
                    )
                )
                next_order += 1
                changed = True
                continue
            next_title = title[:255]
            if row.title != next_title or row.image_url != image_url or not row.is_visible:
                row.title = next_title
                row.image_url = image_url
                row.is_visible = True
                changed = True
            if not row.comment:
                row.comment = comments[index % len(comments)][:280]
                changed = True
        if changed:
            target.save()

    def sync_all_tenants(self) -> int:
        """Refresh popup rows for every tenant. Used by the catalog cron."""
        synced = 0
        for tenant in self.db.query(Tenant).all():
            PromoPopupService(self.db, tenant_id=tenant.id).sync_from_catalog()
            synced += 1
        return synced
