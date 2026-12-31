"""API pública storefront — sin auth, scoped por slug de tenant."""

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ForbiddenError, NotFoundError
from app.models.catalog import CatalogProduct
from app.models.category import Category
from app.models.customer import Customer
from app.models.license import TenantLicense
from app.models.order import Order
from app.models.slider import Slider
from app.models.help_page import HelpPage
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.schemas.order import OrderCreate
from app.schemas.store_settings import StoreSettingsPublicOut
from app.services.base import BaseService
from app.services.order_email_service import OrderEmailService
from app.services.order_lifecycle_service import OrderLifecycleService
from app.services.store_settings_service import StoreSettingsService
from app.utils.order_status import ORDER_PROCESSING
from app.utils.orders import calc_order_total, generate_order_number, normalize_line_items, today


class StoreService(BaseService):
    ECOMMERCE_PRODUCTS = ("ecommerce-b2c", "ecommerce-b2b")

    def _get_public_tenant(self, slug: str) -> Tenant:
        tenant = (
            self.db.query(Tenant)
            .filter(Tenant.slug == slug, Tenant.status == "active")
            .first()
        )
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")

        license_row = (
            self.db.query(TenantLicense)
            .filter(
                TenantLicense.tenant_id == tenant.id,
                TenantLicense.platform_product_id.in_(self.ECOMMERCE_PRODUCTS),
                TenantLicense.status == "active",
            )
            .first()
        )
        if license_row is None:
            raise ForbiddenError("Tienda sin licencia ecommerce activa")

        from app.services.license_account_service import LicenseAccountService

        availability = LicenseAccountService(self.db).availability_for_slug(tenant.slug)
        if availability.closed:
            raise ForbiddenError(availability.message)

        return tenant

    def get_store_info(self, tenant_slug: str) -> dict:
        tenant = self._get_public_tenant(tenant_slug)
        return {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
        }

    def get_store_info_by_host(self, hostname: str) -> dict:
        from app.services.store_custom_domain_service import StoreCustomDomainService

        row = StoreCustomDomainService(self.db).resolve_active_hostname(hostname)
        tenant = self.db.get(Tenant, row.tenant_id)
        if tenant is None:
            raise NotFoundError("Tienda no encontrada")
        return self.get_store_info(tenant.slug)

    def get_store_info_by_id(self, tenant_id: str) -> dict:
        row = (
            self.db.query(Tenant)
            .filter(Tenant.id == tenant_id, Tenant.status == "active")
            .first()
        )
        if row is None:
            raise NotFoundError("Tienda no encontrada")
        tenant = self._get_public_tenant(row.slug)
        return {
            "id": tenant.id,
            "name": tenant.name,
            "slug": tenant.slug,
        }

    def get_store_settings(self, tenant_slug: str) -> StoreSettingsPublicOut:
        tenant = self._get_public_tenant(tenant_slug)
        return StoreSettingsService(self.db).get_or_create_public(tenant.id)

    def list_categories(self, tenant_slug: str) -> list[Category]:
        tenant = self._get_public_tenant(tenant_slug)
        return (
            self.db.query(Category)
            .filter(Category.tenant_id == tenant.id, Category.status == "active")
            .order_by(Category.name)
            .all()
        )

    def list_sliders(self, tenant_slug: str) -> list[Slider]:
        tenant = self._get_public_tenant(tenant_slug)
        return (
            self.db.query(Slider)
            .filter(Slider.tenant_id == tenant.id, Slider.status == "active")
            .order_by(Slider.sort_order, Slider.created_at)
            .all()
        )

    def list_help_pages(self, tenant_slug: str) -> list[HelpPage]:
        tenant = self._get_public_tenant(tenant_slug)
        return (
            self.db.query(HelpPage)
            .filter(HelpPage.tenant_id == tenant.id, HelpPage.status == "active")
            .order_by(HelpPage.sort_order, HelpPage.title)
            .all()
        )

    def get_help_page(self, tenant_slug: str, page_slug: str) -> HelpPage:
        tenant = self._get_public_tenant(tenant_slug)
        page = (
            self.db.query(HelpPage)
            .filter(
                HelpPage.tenant_id == tenant.id,
                HelpPage.slug == page_slug.strip().lower(),
                HelpPage.status == "active",
            )
            .first()
        )
        if page is None:
            raise NotFoundError("Página de ayuda no encontrada")
        return page

    def list_catalog(self, tenant_slug: str) -> list[CatalogProduct]:
        tenant = self._get_public_tenant(tenant_slug)
        return (
            self.db.query(CatalogProduct)
            .filter(CatalogProduct.tenant_id == tenant.id, CatalogProduct.status == "active")
            .order_by(CatalogProduct.title)
            .all()
        )

    def list_best_sellers(self, tenant_slug: str, limit: int = 24) -> list[CatalogProduct]:
        """Return active products ordered by units sold in non-cancelled orders."""
        tenant = self._get_public_tenant(tenant_slug)
        products = (
            self.db.query(CatalogProduct)
            .filter(CatalogProduct.tenant_id == tenant.id, CatalogProduct.status == "active")
            .all()
        )
        by_id = {product.id: product for product in products}
        by_sku = {product.sku.strip().lower(): product for product in products if product.sku}
        by_title = {product.title.strip().lower(): product for product in products if product.title}

        sold: dict[str, int] = {}
        orders = (
            self.db.query(Order)
            .filter(Order.tenant_id == tenant.id, Order.status != "cancelled")
            .all()
        )
        for order in orders:
            for item in order.items or []:
                if not isinstance(item, dict):
                    continue
                product = by_id.get(str(item.get("id") or ""))
                if product is None:
                    product = by_sku.get(str(item.get("sku") or "").strip().lower())
                if product is None:
                    product = by_title.get(str(item.get("product_title") or "").strip().lower())
                if product is None:
                    continue
                try:
                    quantity = max(0, int(item.get("quantity") or 0))
                except (TypeError, ValueError):
                    quantity = 0
                sold[product.id] = sold.get(product.id, 0) + quantity

        ranked = sorted(
            (product for product in products if sold.get(product.id, 0) > 0),
            key=lambda product: (-sold[product.id], product.title.lower()),
        )
        return ranked[: max(1, min(limit, 24))]

    def get_catalog_item(self, tenant_slug: str, item_id: str) -> CatalogProduct:
        tenant = self._get_public_tenant(tenant_slug)
        item = (
            self.db.query(CatalogProduct)
            .filter(
                CatalogProduct.id == item_id,
                CatalogProduct.tenant_id == tenant.id,
                CatalogProduct.status == "active",
            )
            .first()
        )
        if item is None:
            raise NotFoundError("Producto no encontrado")
        return item

    def create_order(
        self,
        tenant_slug: str,
        payload: OrderCreate,
        customer: Customer | None = None,
    ) -> Order:
        tenant = self._get_public_tenant(tenant_slug)
        count = self.db.query(Order).filter(Order.tenant_id == tenant.id).count()
        items = normalize_line_items([item.model_dump() for item in payload.items])
        shipping_amount = self._configured_shipping(tenant.id)

        customer_id = payload.customer_id
        customer_name = payload.customer_name.strip()
        customer_email = payload.customer_email
        customer_phone = payload.customer_phone
        city = payload.city

        if customer is not None:
            customer_id = customer.id
            if not customer_name:
                customer_name = f"{customer.first_name} {customer.last_name}".strip()
            if not customer_email:
                customer_email = customer.email
            if not customer_phone:
                customer_phone = customer.phone
            if not city:
                city = customer.city

        OrderLifecycleService(self.db).require_checkout_contact(
            customer_name=customer_name,
            customer_email=customer_email,
            customer_phone=customer_phone,
            shipping_address=payload.shipping_address,
            city=city,
        )

        order = Order(
            tenant_id=tenant.id,
            order_number=generate_order_number(count),
            customer_id=customer_id,
            customer_name=customer_name,
            customer_email=customer_email,
            customer_phone=customer_phone,
            shipping_address=payload.shipping_address,
            city=city,
            status=ORDER_PROCESSING,
            payment_status="pending",
            payment_method=(payload.payment_method or "").strip(),
            items=items,
            total=calc_order_total(items) + shipping_amount,
            notes=payload.notes,
            created_at=today(),
        )
        self.db.add(order)
        self.commit()
        self.db.refresh(order)
        if (order.payment_method or "").strip().lower() != "transfer":
            OrderEmailService(self.db).send_purchase_confirmation(order)
        return order

    def _configured_shipping(self, tenant_id: str) -> int:
        """Return the shipping amount saved in store settings."""
        row = (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == tenant_id)
            .first()
        )
        return max(0, int(getattr(row, "shipping_amount", 0) or 0))
