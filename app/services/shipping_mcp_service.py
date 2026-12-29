"""Tenant-scoped shipping cost and order total tools for the WhatsApp bot."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.store_settings import StoreSettings
from app.services.base import BaseService
from app.services.product_catalog_mcp_service import ProductCatalogMcpService
from app.services.store_settings_service import _resolve_currency
from app.utils.money import format_money

SHIPPING_TOOL_NAMES = frozenset({"get_shipping_cost", "quote_order_total"})

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_shipping_cost",
        "description": "Read the shipping cost configured for this store.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "quote_order_total",
        "description": (
            "Calculate product subtotal, shipping, and order total for this store. "
            "Use it after the customer confirms products, sizes, and quantities."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "description": "Products to include in the quote.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "sku": {"type": "string"},
                            "product_id": {"type": "string"},
                            "quantity": {"type": "integer"},
                            "size": {"type": "string"},
                        },
                    },
                }
            },
            "required": ["items"],
        },
    },
]


class ShippingMcpService(BaseService):
    """Quotes shipping and order totals for one tenant."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.catalog = ProductCatalogMcpService(db, tenant_id)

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
        if name == "get_shipping_cost":
            return self.get_shipping_cost()
        if name == "quote_order_total":
            items = args.get("items") if isinstance(args.get("items"), list) else []
            return self.quote_order_total(items)
        return {"error": f"Unknown tool: {name}"}

    def get_shipping_cost(self) -> dict[str, Any]:
        row = self._settings()
        if row is None:
            return {"error": "Store settings not found"}
        amount = max(0, int(getattr(row, "shipping_amount", 0) or 0))
        symbol, locale, currency = self._currency_meta(row)
        return {
            "tenant_scoped": True,
            "shipping_amount": amount,
            "currency_symbol": symbol,
            "shipping_label": format_money(amount, symbol, locale=locale, currency=currency),
            "free_shipping": amount == 0,
        }

    def quote_order_total(self, items: list[Any]) -> dict[str, Any]:
        if not items:
            return {"error": "items is required"}
        shipping = self.get_shipping_cost()
        if "error" in shipping:
            return shipping
        lines: list[dict[str, Any]] = []
        subtotal = 0
        for raw in items[:12]:
            if not isinstance(raw, dict):
                continue
            line = self._quote_line(raw)
            if "error" in line:
                return line
            lines.append(line)
            subtotal += int(line["line_total"])
        if not lines:
            return {"error": "No valid items to quote"}
        shipping_amount = int(shipping["shipping_amount"])
        total = subtotal + shipping_amount
        symbol = str(shipping["currency_symbol"] or "")
        row = self._settings()
        _symbol, locale, currency = self._currency_meta(row) if row is not None else ("", "", "")
        return {
            "tenant_scoped": True,
            "items": lines,
            "subtotal": subtotal,
            "shipping_amount": shipping_amount,
            "total": total,
            "currency_symbol": symbol,
            "subtotal_label": format_money(subtotal, symbol, locale=locale, currency=currency),
            "shipping_label": format_money(shipping_amount, symbol, locale=locale, currency=currency),
            "total_label": format_money(total, symbol, locale=locale, currency=currency),
        }

    def _quote_line(self, raw: dict[str, Any]) -> dict[str, Any]:
        quantity = max(1, int(raw.get("quantity") or 1))
        size = str(raw.get("size") or "").strip()
        found = self.catalog.get_product(
            product_id=str(raw.get("product_id") or ""),
            sku=str(raw.get("sku") or ""),
        )
        if "error" in found:
            return found
        product = found["product"]
        unit_price = product.get("price")
        variants = product.get("variants") if isinstance(product.get("variants"), list) else []
        if variants:
            if not size:
                return {"error": f"size is required for {product.get('title') or product.get('sku')}"}
            match = next(
                (
                    item
                    for item in variants
                    if str(item.get("size") or "").strip().lower() == size.lower()
                ),
                None,
            )
            if match is None:
                return {"error": f"Size {size} was not found for {product.get('sku')}"}
            unit_price = int(match.get("price") or 0)
        unit_price = int(unit_price or 0)
        return {
            "sku": product.get("sku"),
            "title": product.get("title"),
            "size": size,
            "quantity": quantity,
            "unit_price": unit_price,
            "line_total": unit_price * quantity,
        }

    def _settings(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def _currency_meta(self, row: StoreSettings) -> tuple[str, str, str]:
        _cid, code, symbol, locale, _decimals = _resolve_currency(self.db, row)
        return symbol or "", locale or "", code or ""
