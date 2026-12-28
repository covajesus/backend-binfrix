"""Minimal MCP JSON-RPC handler for the tenant product catalog."""

from __future__ import annotations

from typing import Any

from app.services.product_catalog_mcp_service import ProductCatalogMcpService

PROTOCOL_VERSION = "2024-11-05"


def handle_mcp_request(service: ProductCatalogMcpService, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Return a JSON-RPC response, or None for notifications."""
    method = str(payload.get("method") or "")
    request_id = payload.get("id")
    if request_id is None:
        return None
    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "binfrix-products", "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": service.tool_definitions()})
    if method == "tools/call":
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        data = service.call_tool(name, arguments)
        is_error = "error" in data
        return _result(
            request_id,
            {
                "content": [{"type": "text", "text": _as_text(data)}],
                "isError": is_error,
            },
        )
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _as_text(data: dict[str, Any]) -> str:
    import json

    return json.dumps(data, ensure_ascii=False)
