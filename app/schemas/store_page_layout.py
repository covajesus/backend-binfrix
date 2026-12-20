"""DTOs for the storefront home-page block layout."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

BlockType = Literal[
    "template",
    "hero",
    "text",
    "image",
    "button",
    "products",
    "categories",
]

ALLOWED_PROP_KEYS = {
    "title",
    "subtitle",
    "text",
    "image_url",
    "button_label",
    "button_url",
    "align",
    "background",
    "text_color",
    "limit",
}


def _safe_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if lowered.startswith(("https://", "http://", "/", "#")) and not lowered.startswith("//"):
        return cleaned[:500]
    return ""


class PageBlock(BaseModel):
    """One block placed on the home page."""

    id: str = Field(min_length=1, max_length=64)
    type: BlockType
    props: dict[str, Any] = Field(default_factory=dict)

    @field_validator("props")
    @classmethod
    def clean_props(cls, value: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for key, raw in value.items():
            if key not in ALLOWED_PROP_KEYS:
                continue
            if key in {"image_url", "button_url"}:
                cleaned[key] = _safe_url(str(raw or ""))
            elif key == "limit":
                try:
                    cleaned[key] = max(1, min(24, int(raw)))
                except (TypeError, ValueError):
                    cleaned[key] = 8
            elif key == "align":
                cleaned[key] = raw if raw in {"left", "center", "right"} else "left"
            elif key in {"background", "text_color"}:
                color = str(raw or "").strip()
                cleaned[key] = color if _is_hex_color(color) else ""
            else:
                cleaned[key] = str(raw or "")[:2000]
        return cleaned


def _is_hex_color(value: str) -> bool:
    if not value:
        return True
    if not value.startswith("#") or len(value) not in {4, 7}:
        return False
    return all(char in "0123456789abcdefABCDEF" for char in value[1:])


class StorePageLayoutUpdate(BaseModel):
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list, max_length=40)


class StorePageLayoutOut(BaseModel):
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list)
