"""Composite MCP tools for one tenant: catalog products and payment methods."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services.base import BaseService
from app.services.payment_methods_mcp_service import (
    PAYMENT_TOOL_NAMES,
    PaymentMethodsMcpService,
)
from app.services.product_catalog_mcp_service import ProductCatalogMcpService
from app.services.shipping_mcp_service import SHIPPING_TOOL_NAMES, ShippingMcpService


class StoreMcpService(BaseService):
    """Dispatches MCP and DeepSeek tools to the catalog or payment services."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.catalog = ProductCatalogMcpService(db, tenant_id)
        self.payments = PaymentMethodsMcpService(db, tenant_id)
        self.shipping = ShippingMcpService(db, tenant_id)

    def tool_definitions(self) -> list[dict[str, Any]]:
        return [
            *self.catalog.tool_definitions(),
            *self.payments.tool_definitions(),
            *self.shipping.tool_definitions(),
        ]

    def deepseek_tools(self) -> list[dict[str, Any]]:
        return [
            *self.catalog.deepseek_tools(),
            *self.payments.deepseek_tools(),
            *self.shipping.deepseek_tools(),
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        if name in PAYMENT_TOOL_NAMES:
            return self.payments.call_tool(name, arguments)
        if name in SHIPPING_TOOL_NAMES:
            return self.shipping.call_tool(name, arguments)
        return self.catalog.call_tool(name, arguments)
