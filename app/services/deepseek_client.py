"""DeepSeek chat client. The API key always comes from the current tenant."""

from __future__ import annotations

from typing import Any

import httpx

from app.config import get_settings
from app.core.exceptions import AppError


class DeepSeekClient:
    """Calls DeepSeek chat completions with one tenant API key."""

    def __init__(self, api_key: str):
        self.api_key = (api_key or "").strip()
        settings = get_settings()
        self.base_url = settings.deepseek_api_base.rstrip("/")
        self.model = settings.deepseek_model

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise AppError("DeepSeek API key is not configured for this store")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "thinking": {"type": "disabled"},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        try:
            with httpx.Client(timeout=45.0) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise AppError("Could not reach DeepSeek", 502) from exc
        if response.status_code >= 400:
            raise AppError(f"DeepSeek rejected the request ({response.status_code})", 502)
        data = response.json() if response.content else {}
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise AppError("DeepSeek returned an empty reply", 502)
        message = choices[0].get("message") or {}
        if not isinstance(message, dict):
            raise AppError("DeepSeek returned an empty reply", 502)
        return message
