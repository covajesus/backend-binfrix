"""Tenant-scoped product catalog tools exposed to the WhatsApp bot and MCP clients."""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.catalog import CatalogProduct
from app.models.store_settings import StoreSettings
from app.services.base import BaseService
from app.utils.catalog_offers import asks_for_offers, compare_at_price
from app.utils.money import format_money

SEARCH_LIMIT = 8
OFFER_LIMIT = 12
DESCRIPTION_LIMIT = 400
IMAGE_LIMIT = 6

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_products",
        "description": (
            "Search active products in this store only. "
            "Use a short query such as a product name, size, or category."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Product name, SKU, size, or category.",
                }
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_product",
        "description": "Read one active product from this store by id or SKU.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "Product id."},
                "sku": {"type": "string", "description": "Product SKU."},
            },
        },
    },
    {
        "name": "list_categories",
        "description": "List categories that currently have active products in this store.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_offers",
        "description": (
            "List active products currently on sale in this store. "
            "Use this when the customer asks about offers, discounts, or promotions."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_product_images",
        "description": (
            "Return public image URLs for one active product in this store. "
            "Use this when the customer asks to see photos."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "product_id": {"type": "string", "description": "Product id."},
                "sku": {"type": "string", "description": "Product SKU."},
                "color": {"type": "string", "description": "Optional color to prefer."},
            },
        },
    },
]


def product_mcp_url(public_base: str | None = None) -> str:
    """Public MCP endpoint. The tenant is selected by the MCP token, not by the URL."""
    settings = get_settings()
    base = (public_base or settings.api_public_url).rstrip("/")
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://") :]
    return f"{base}{settings.api_prefix}/mcp"


def whatsapp_bot_ready(row: StoreSettings | None) -> bool:
    """True when this tenant has WhatsApp Cloud API and its own DeepSeek key."""
    if row is None:
        return False
    from app.services.whatsapp_service import whatsapp_cloud_ready

    return bool(
        (getattr(row, "deepseek_api_key", None) or "").strip()
        and whatsapp_cloud_ready(row)
    )


def conversation_bot_allowed(row: StoreSettings | None, conversation) -> bool:
    """True when this chat should receive an automatic reply."""
    if not whatsapp_bot_ready(row) or conversation is None:
        return False
    if getattr(row, "whatsapp_bot_enabled", False):
        return bool(getattr(conversation, "bot_enabled", True))
    return bool(getattr(conversation, "bot_solo_enabled", False))


class ProductCatalogMcpService(BaseService):
    """Reads active catalog products for one tenant. Never crosses tenant boundaries."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id

    def tool_definitions(self) -> list[dict[str, Any]]:
        return TOOL_DEFINITIONS

    def deepseek_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["inputSchema"],
                },
            }
            for tool in TOOL_DEFINITIONS
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if name == "search_products":
            return self.search_products(str(args.get("query") or ""))
        if name == "get_product":
            return self.get_product(
                product_id=str(args.get("product_id") or ""),
                sku=str(args.get("sku") or ""),
            )
        if name == "list_categories":
            return self.list_categories()
        if name == "list_offers":
            return self.list_offers()
        if name == "get_product_images":
            return self.get_product_images(
                product_id=str(args.get("product_id") or ""),
                sku=str(args.get("sku") or ""),
                color=str(args.get("color") or ""),
            )
        return {"error": f"Unknown tool: {name}"}

    def search_products(self, query: str) -> dict[str, Any]:
        text = (query or "").strip()
        if asks_for_offers(text):
            return self.list_offers()
        rows = self._active_query()
        if text:
            like = f"%{text}%"
            rows = rows.filter(
                or_(
                    CatalogProduct.title.ilike(like),
                    CatalogProduct.sku.ilike(like),
                    CatalogProduct.category.ilike(like),
                    CatalogProduct.description.ilike(like),
                )
            )
        products = rows.order_by(CatalogProduct.title.asc()).limit(SEARCH_LIMIT).all()
        return {
            "tenant_scoped": True,
            "query": text,
            "count": len(products),
            "products": [self._summary(item) for item in products],
        }

    def get_product(self, product_id: str = "", sku: str = "") -> dict[str, Any]:
        found = self._find_product(product_id, sku)
        if "error" in found:
            return found
        return {"product": self._detail(found["product"])}

    def _find_product(self, product_id: str = "", sku: str = "") -> dict[str, Any]:
        product_id = (product_id or "").strip()
        sku = (sku or "").strip()
        if not product_id and not sku:
            return {"error": "product_id or sku is required"}
        query = self._active_query()
        if product_id:
            query = query.filter(CatalogProduct.id == product_id)
        else:
            query = query.filter(CatalogProduct.sku == sku)
        product = query.first()
        if product is None:
            return {"error": "Product not found in this store"}
        return {"product": product}

    def get_product_images(self, product_id: str = "", sku: str = "", color: str = "") -> dict[str, Any]:
        """Return public HTTPS image URLs for one product in this tenant."""
        found = self._find_product(product_id, sku)
        if "error" in found:
            return found
        product = found["product"]
        images = self._image_urls(product, color)
        return {
            "id": product.id,
            "sku": product.sku,
            "title": product.title,
            "color": (color or "").strip(),
            "count": len(images),
            "images": images,
        }

    def list_offers(self) -> dict[str, Any]:
        """Return active products whose regular price is higher than the selling price."""
        products = []
        seen: set[tuple[str, int, int]] = set()
        for item in self._active_query().order_by(CatalogProduct.title.asc()).all():
            summary = self._summary(item)
            if not summary.get("on_sale"):
                continue
            key = (str(summary.get("title") or ""), int(summary.get("price_from") or 0), int(summary.get("compare_at_price") or 0))
            if key in seen:
                continue
            seen.add(key)
            products.append(summary)
            if len(products) >= OFFER_LIMIT:
                break
        return {
            "tenant_scoped": True,
            "count": len(products),
            "products": products,
        }

    def list_categories(self) -> dict[str, Any]:
        rows = (
            self._active_query()
            .with_entities(CatalogProduct.category)
            .distinct()
            .all()
        )
        categories = sorted(
            {str(row[0]).strip() for row in rows if str(row[0] or "").strip()}
        )
        return {"categories": categories}

    def _active_query(self):
        return self.db.query(CatalogProduct).filter(
            CatalogProduct.tenant_id == self.tenant_id,
            CatalogProduct.status == "active",
        )

    def _settings(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def _currency_meta(self) -> tuple[str, str, str]:
        row = self._settings()
        if row is None:
            return "", "", ""
        from app.services.store_settings_service import _resolve_currency

        _cid, code, symbol, locale, _decimals = _resolve_currency(self.db, row)
        return symbol or "", locale or "", code or ""

    def _currency_symbol(self) -> str:
        symbol, _locale, _code = self._currency_meta()
        return symbol

    def _store_url(self) -> str:
        row = self._settings()
        return (getattr(row, "store_url", None) or "").strip().rstrip("/") if row else ""

    def _summary(self, product: CatalogProduct) -> dict[str, Any]:
        symbol, locale, currency = self._currency_meta()
        store_url = self._store_url()
        variants = self._variant_rows(product)
        prices = [int(item["price"] or 0) for item in variants if int(item.get("price") or 0) > 0]
        base_price = int(product.price or 0)
        price_varies = len(set(prices)) > 1
        display_price = min(prices) if prices else base_price
        regular_price = compare_at_price(
            display_price,
            int(product.compare_at_price or 0),
            product.description or "",
        )
        price_label = format_money(display_price, symbol, locale=locale, currency=currency)
        if price_varies:
            price_label = f"Desde {price_label}"
        labeled_variants = [
            {
                **item,
                "price_label": format_money(
                    int(item.get("price") or 0), symbol, locale=locale, currency=currency
                ),
            }
            for item in variants
        ]
        payload = {
            "id": product.id,
            "sku": product.sku,
            "title": product.title,
            "category": product.category or "",
            "price": None if price_varies else display_price,
            "price_from": display_price,
            "price_varies": price_varies,
            "price_label": price_label,
            "compare_at_price": regular_price or None,
            "compare_at_price_label": (
                format_money(regular_price, symbol, locale=locale, currency=currency)
                if regular_price
                else None
            ),
            "on_sale": bool(regular_price),
            "stock": int(product.stock or 0),
            "url": f"{store_url}/product/{product.id}" if store_url else "",
            "has_images": bool(self._image_urls(product)),
        }
        if labeled_variants:
            payload["sizes"] = sorted({item["size"] for item in labeled_variants if item.get("size")})
            payload["variants"] = labeled_variants
        return payload

    def _detail(self, product: CatalogProduct) -> dict[str, Any]:
        detail = self._summary(product)
        detail["description"] = (product.description or "")[:DESCRIPTION_LIMIT]
        detail["images"] = self._image_urls(product)
        return detail

    def _image_urls(self, product: CatalogProduct, color: str = "") -> list[str]:
        urls: list[str] = []
        wanted = (color or "").strip().lower()
        color_images = product.color_images if isinstance(product.color_images, dict) else {}
        if wanted:
            for key, values in color_images.items():
                if str(key).strip().lower() == wanted:
                    urls.extend(self._as_urls(values))
        gallery = product.images if isinstance(product.images, list) else []
        urls.extend(self._as_urls(gallery))
        if not wanted:
            for values in color_images.values():
                urls.extend(self._as_urls(values))
        unique: list[str] = []
        for url in urls:
            public = self._public_https_url(url)
            if public and public not in unique:
                unique.append(public)
            if len(unique) >= IMAGE_LIMIT:
                break
        return unique

    def _as_urls(self, values: object) -> list[str]:
        if isinstance(values, str):
            text = values.strip()
            return [text] if text else []
        if isinstance(values, list):
            return [str(item).strip() for item in values if str(item or "").strip()]
        return []

    def _public_https_url(self, url: str) -> str:
        text = (url or "").strip()
        if text.startswith("https://"):
            return text
        if text.startswith("/"):
            base = get_settings().api_public_url.rstrip("/")
            if base.startswith("https://"):
                return f"{base}{text}"
        return ""

    def _variant_rows(self, product: CatalogProduct) -> list[dict[str, Any]]:
        variants = product.variants if isinstance(product.variants, list) else []
        rows: list[dict[str, Any]] = []
        for item in variants[:24]:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "title": str(item.get("title") or item.get("name") or ""),
                    "sku": str(item.get("sku") or ""),
                    "size": str(item.get("size") or "").strip(),
                    "color": str(item.get("color") or "").strip(),
                    "price": int(item.get("price") or 0),
                    "stock": int(item.get("stock") or 0),
                }
            )
        return rows
