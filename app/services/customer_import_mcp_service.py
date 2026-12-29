"""MCP tools that list and import store customers, including labeled test customers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.services.base import BaseService
from app.services.customer_service import CustomerService

CUSTOMER_IMPORT_TOOL_NAMES = {
    "list_customers",
    "import_customers",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_customers",
        "description": (
            "List customers already registered in this store. "
            "testing_status_id 1 marks a fake or test customer and 0 marks a real customer. "
            "Use this to check which emails are already loaded."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "import_customers",
        "description": (
            "Bulk-load store customers. Real customers must use testing_status_id 0 "
            "and names, emails, and phones copied from the merchant's records. "
            "Fake or test customers can be loaded when testing_status_id is 1. "
            "Existing emails are kept and not rewritten."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "customers": {
                    "type": "array",
                    "description": (
                        "Customers to load. Use testing_status_id 1 for fake or test customers "
                        "and 0 for real customers."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "first_name": {"type": "string"},
                            "last_name": {"type": "string"},
                            "email": {"type": "string"},
                            "phone": {"type": "string"},
                            "city": {"type": "string"},
                            "notes": {"type": "string"},
                            "testing_status_id": {
                                "type": "integer",
                                "enum": [0, 1],
                                "description": "1 marks a fake or test customer. 0 marks a real customer.",
                            },
                            "created_at": {
                                "type": "string",
                                "description": "Original registration date in ISO format.",
                            },
                        },
                        "required": ["first_name", "last_name", "email"],
                    },
                }
            },
            "required": ["customers"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    },
]


class CustomerImportMcpService(BaseService):
    """Lists and imports store customers for one tenant. Never deletes stored customers."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.customers = CustomerService(db, tenant_id=tenant_id)

    def tool_definitions(self) -> list[dict[str, Any]]:
        return TOOL_DEFINITIONS

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if name == "list_customers":
            return self.list_customers()
        if name == "import_customers":
            customers = args.get("customers")
            if not isinstance(customers, list):
                return {"error": "customers must be a list of customer objects"}
            if len(customers) > 100:
                return {"error": "Import at most 100 customers per call"}
            return self.customers.import_customers(customers)
        return {"error": f"Unknown tool: {name}"}

    def list_customers(self) -> dict[str, Any]:
        """Return stored customers without passwords or hashes."""
        rows = self.customers.list_customers()
        return {
            "count": len(rows),
            "customers": [
                {
                    "id": row.id,
                    "first_name": row.first_name,
                    "last_name": row.last_name,
                    "email": row.email,
                    "phone": row.phone,
                    "city": row.city,
                    "status": row.status,
                    "testing_status_id": int(row.testing_status_id or 0),
                    "created_at": row.created_at.isoformat() if row.created_at else "",
                }
                for row in rows
            ],
        }
