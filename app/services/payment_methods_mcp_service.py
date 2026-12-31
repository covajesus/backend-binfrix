"""Tenant-scoped payment method tools for the WhatsApp bot and MCP clients."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.store_settings import StoreSettings
from app.payments.catalog import merge_payment_methods, transfer_accounts, transfer_has_account_number
from app.services.base import BaseService

PAYMENT_TOOL_NAMES = frozenset({"list_payment_methods"})

METHOD_LABELS = {
    "webpay": "Webpay / Transbank",
    "transfer": "Transferencia bancaria",
    "pago_movil": "Pago móvil",
    "zelle": "Zelle",
    "binance": "Binance Pay",
    "payu": "PayU",
    "wompi": "Wompi",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_payment_methods",
        "description": (
            "List payment methods enabled for this store. "
            "Use it during checkout and offer only the methods it returns."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    }
]


class PaymentMethodsMcpService(BaseService):
    """Reads enabled checkout methods for one tenant. Secrets are never returned."""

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
        if name == "list_payment_methods":
            return self.list_payment_methods()
        return {"error": f"Unknown tool: {name}"}

    def list_payment_methods(self) -> dict[str, Any]:
        """Return enabled methods for the store payment country, without secrets."""
        row = self._settings()
        if row is None:
            return {"error": "Store settings not found"}
        country = (row.payment_country or "CL").strip().upper() or "CL"
        methods = merge_payment_methods(row.payment_methods)
        bucket = methods.get(country) if isinstance(methods.get(country), dict) else {}
        enabled: list[dict[str, Any]] = []
        for method_id, config in bucket.items():
            if not isinstance(config, dict) or not config.get("enabled"):
                continue
            enabled.append(self._public_method(method_id, config, row))
        ready = [item for item in enabled if item.get("ready")]
        payload: dict[str, Any] = {
            "tenant_scoped": True,
            "payment_country": country,
            "count": len(ready),
            "methods": ready,
            "checkout_url": self._checkout_url(row),
        }
        if not ready:
            payload["needs_human"] = True
            payload["handoff_reason"] = "payment_unavailable"
            payload["message"] = (
                "No hay un medio de pago listo para compartir con el cliente. "
                "Indica con respeto que una persona del equipo le atenderá para completar el pago."
            )
        return payload

    def _public_method(self, method_id: str, config: dict[str, Any], row: StoreSettings) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": method_id,
            "label": METHOD_LABELS.get(method_id, method_id),
            "environment": str(config.get("environment") or "sandbox"),
            "ready": True,
        }
        if method_id == "pago_movil":
            payload["bank"] = str(config.get("bank") or "")
            payload["rif"] = str(config.get("rif") or "")
            payload["phone"] = str(config.get("phone") or "")
            payload["mode"] = str(config.get("mode") or "manual")
        elif method_id == "zelle":
            payload["holder_name"] = str(config.get("holder_name") or "")
            payload["email"] = str(config.get("email") or "")
            payload["phone"] = str(config.get("phone") or "")
        elif method_id == "binance":
            payload["currency"] = str(config.get("currency") or "USDT")
        elif method_id in {"webpay", "payu", "wompi"}:
            payload["checkout_url"] = self._checkout_url(row)
        elif method_id == "transfer":
            accounts = transfer_accounts(config)
            primary = accounts[0] if accounts else {}
            payload["checkout_url"] = self._checkout_url(row)
            payload["bank"] = str(primary.get("bank") or config.get("bank") or "")
            payload["account_holder"] = str(primary.get("account_holder") or config.get("account_holder") or "")
            payload["account_number"] = str(primary.get("account_number") or config.get("account_number") or "")
            payload["account_type"] = str(primary.get("account_type") or config.get("account_type") or "")
            payload["identity_number"] = str(primary.get("identity_number") or config.get("identity_number") or "")
            payload["accounts"] = accounts
            payload["ready"] = transfer_has_account_number(config)
            payload["note"] = (
                "Comparte todas las cuentas de accounts para la transferencia. "
                "Pide que envíe el comprobante por este chat. "
                "El pedido queda pendiente hasta verificar el comprobante."
            )
        return payload

    def _settings(self) -> StoreSettings | None:
        return (
            self.db.query(StoreSettings)
            .filter(StoreSettings.tenant_id == self.tenant_id)
            .first()
        )

    def _checkout_url(self, row: StoreSettings) -> str:
        store_url = (row.store_url or "").strip().rstrip("/")
        return f"{store_url}/checkout" if store_url else ""
