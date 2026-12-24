"""DTOs for the storefront home-page block layout."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

BlockType = Literal[
    "template",
    "hero",
    "text",
    "image",
    "button",
    "products",
    "featured_products",
    "best_sellers",
    "categories",
    "category_tiles",
    "collections",
    "product_carousel",
    "blog",
    "instagram",
    "search",
    "columns",
    "menu",
    "slider",
    "contact",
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
    "columns",
    "column",
    "placeholder",
    "menu_direction",
    "links",
    "link_index",
    "slides",
    "fields",
    "autoplay",
    "show_text",
    "product_source",
    "items",
    "success_message",
    "source",
    "show_button_icon",
    "button_icon",
    "button_icon_position",
    "button_background",
    "button_text_color",
}

BUTTON_ICONS = {
    "paper-plane",
    "envelope",
    "paper-plane-regular",
    "arrow-right",
    "check",
    "comment",
    "phone",
    "whatsapp",
}

FIELD_TYPES = {"text", "email", "tel", "textarea", "number"}
MAX_FIELDS = 20
MAX_SLIDES = 12

MAX_CHILDREN = 24
MAX_LINKS = 20


def _safe_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if lowered.startswith(("https://", "http://", "/", "#")) and not lowered.startswith("//"):
        return cleaned[:500]
    return ""


def _is_hex_color(value: str) -> bool:
    if not value:
        return True
    if not value.startswith("#") or len(value) not in {4, 7}:
        return False
    return all(char in "0123456789abcdefABCDEF" for char in value[1:])


def _clean_int(raw: Any, minimum: int, maximum: int, fallback: int) -> int:
    try:
        return max(minimum, min(maximum, int(raw)))
    except (TypeError, ValueError):
        return fallback


def _clean_links(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    links: list[dict[str, str]] = []
    for item in raw[:MAX_LINKS]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()[:120]
        url = _safe_url(str(item.get("url") or ""))
        link = {"label": label, "url": url or "/"}
        align = item.get("align")
        if align in {"left", "center", "right"}:
            link["align"] = align
        for key in ("background", "text_color"):
            color = str(item.get(key) or "").strip()
            if color and _is_hex_color(color):
                link[key] = color
        links.append(link)
    return links


def _clean_slides(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    slides: list[dict[str, str]] = []
    for item in raw[:MAX_SLIDES]:
        if not isinstance(item, dict):
            continue
        slides.append(
            {
                "title": str(item.get("title") or "").strip()[:200],
                "subtitle": str(item.get("subtitle") or "").strip()[:300],
                "image_url": _safe_url(str(item.get("image_url") or "")),
                "button_label": str(item.get("button_label") or "").strip()[:120],
                "button_url": _safe_url(str(item.get("button_url") or "")) or "/",
            }
        )
    return slides


def _clean_fields(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    fields: list[dict[str, Any]] = []
    for index, item in enumerate(raw[:MAX_FIELDS]):
        if not isinstance(item, dict):
            continue
        field_type = item.get("type") if item.get("type") in FIELD_TYPES else "text"
        field_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(item.get("id") or f"field-{index + 1}"))[:64]
        fields.append(
            {
                "id": field_id or f"field-{index + 1}",
                "label": str(item.get("label") or "").strip()[:120],
                "placeholder": str(item.get("placeholder") or "").strip()[:200],
                "type": field_type,
                "required": bool(item.get("required")),
            }
        )
        if item.get("width") in {"half", "full"}:
            fields[-1]["width"] = item["width"]
    return fields


class PageBlock(BaseModel):
    """One block placed on the home page, optionally containing nested blocks."""

    id: str = Field(min_length=1, max_length=64)
    type: BlockType
    props: dict[str, Any] = Field(default_factory=dict)
    children: list["PageBlock"] = Field(default_factory=list, max_length=MAX_CHILDREN)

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
                cleaned[key] = _clean_int(raw, 1, 24, 8)
            elif key == "columns":
                cleaned[key] = _clean_int(raw, 1, 4, 2)
            elif key == "column":
                cleaned[key] = _clean_int(raw, 0, 3, 0)
            elif key == "align":
                cleaned[key] = raw if raw in {"left", "center", "right"} else "left"
            elif key == "menu_direction":
                cleaned[key] = raw if raw in {"horizontal", "vertical"} else "horizontal"
            elif key == "links":
                cleaned[key] = _clean_links(raw)
            elif key == "slides":
                cleaned[key] = _clean_slides(raw)
            elif key == "fields":
                cleaned[key] = _clean_fields(raw)
            elif key in {"autoplay", "show_button_icon", "show_text"}:
                cleaned[key] = bool(raw)
            elif key == "product_source":
                cleaned[key] = raw if raw in {"all", "featured", "best_sellers"} else "all"
            elif key == "items":
                cleaned[key] = [
                    {
                        "title": str(item.get("title") or "").strip()[:200],
                        "date": str(item.get("date") or "").strip()[:60],
                        "text": str(item.get("text") or "").strip()[:500],
                        "image_url": _safe_url(str(item.get("image_url") or "")),
                        "url": _safe_url(str(item.get("url") or "")) or "/",
                    }
                    for item in (raw if isinstance(raw, list) else [])[:12]
                    if isinstance(item, dict)
                ]
            elif key == "button_icon":
                cleaned[key] = raw if raw in BUTTON_ICONS else "paper-plane"
            elif key == "button_icon_position":
                cleaned[key] = raw if raw in {"left", "right"} else "left"
            elif key == "source":
                cleaned[key] = raw if raw in {"store", "custom"} else "store"
            elif key in {"background", "text_color", "button_background", "button_text_color"}:
                color = str(raw or "").strip()
                cleaned[key] = color if _is_hex_color(color) else ""
            else:
                cleaned[key] = str(raw or "")[:2000]
        return cleaned

    @field_validator("children")
    @classmethod
    def reject_nested_columns(cls, value: list["PageBlock"]) -> list["PageBlock"]:
        for child in value:
            if child.type == "columns" or child.children:
                raise ValueError("Columns cannot contain other column layouts")
        return value


class StorePageLayoutUpdate(BaseModel):
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list, max_length=40)


class StorePageLayoutOut(BaseModel):
    enabled: bool = False
    blocks: list[PageBlock] = Field(default_factory=list)
