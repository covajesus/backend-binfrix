"""Minimal MCP JSON-RPC handler for tenant store tools."""

from __future__ import annotations

from typing import Any, Protocol

PROTOCOL_VERSION = "2025-03-26"


class McpToolService(Protocol):
    """Any tenant-scoped MCP service that lists and runs tools."""

    def tool_definitions(self) -> list[dict[str, Any]]: ...

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]: ...


def handle_mcp_request(
    service: McpToolService,
    payload: dict[str, Any],
    instructions: str = "",
) -> dict[str, Any] | None:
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
                "serverInfo": {"name": "binfrix-store", "version": "1.2.0"},
                **({"instructions": instructions} if instructions else {}),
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
