"""MCP surface for ChatGPT: store tools, review import, and customer import."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services.base import BaseService
from app.services.customer_import_mcp_service import (
    CUSTOMER_IMPORT_TOOL_NAMES,
    CustomerImportMcpService,
)
from app.services.review_import_mcp_service import REVIEW_IMPORT_TOOL_NAMES, ReviewImportMcpService
from app.services.store_mcp_service import StoreMcpService

SERVER_INSTRUCTIONS = (
    "Use search_products or get_product to match catalog items. "
    "Use read_old_site_page to read the merchant's previous website. "
    "Use import_product_reviews only with real ratings, authors, and comments copied from that site. "
    "Never invent ratings. Never delete or rewrite existing reviews. "
    "Use import_customers with testing_status_id 0 only for real names, emails, and phones "
    "from the merchant's records. Fake or test customers can be loaded with testing_status_id 1. "
    "Never delete or rewrite existing customers. "
    "Use assign_review_customer only when the review and the customer both have testing_status_id 0."
)


class ChatGptMcpService(BaseService):
    """Tenant MCP used by ChatGPT. WhatsApp keeps the read-only store tools."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.store = StoreMcpService(db, tenant_id)
        self.reviews = ReviewImportMcpService(db, tenant_id)
        self.customers = CustomerImportMcpService(db, tenant_id)

    def tool_definitions(self) -> list[dict[str, Any]]:
        return [
            *self.store.tool_definitions(),
            *self.reviews.tool_definitions(),
            *self.customers.tool_definitions(),
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        if name in REVIEW_IMPORT_TOOL_NAMES:
            return self.reviews.call_tool(name, arguments)
        if name in CUSTOMER_IMPORT_TOOL_NAMES:
            return self.customers.call_tool(name, arguments)
        return self.store.call_tool(name, arguments)
