"""MCP tools that import historical product reviews from a previous website."""

from __future__ import annotations

import ipaddress
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.services.base import BaseService
from app.services.product_review_service import ProductReviewService

REVIEW_IMPORT_TOOL_NAMES = {
    "read_old_site_page",
    "list_imported_reviews",
    "import_product_reviews",
    "list_product_reviews",
    "assign_review_customer",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "read_old_site_page",
        "description": (
            "Read one public page from the merchant's previous website and return its visible text. "
            "Use this when the user wants to copy old product ratings. "
            "Do not invent reviews that are not on the page."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Public http or https URL of the previous website page.",
                }
            },
            "required": ["url"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "list_imported_reviews",
        "description": (
            "List historical reviews already imported into this store. "
            "Use this to check what was loaded from the previous website."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "import_product_reviews",
        "description": (
            "Bulk-load historical product reviews copied from the previous website. "
            "Use this only with real ratings, author names, and comments from that site. "
            "Never invent ratings or rewrite existing records. Existing reviews are kept."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reviews": {
                    "type": "array",
                    "description": "Historical reviews copied from the previous website.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "product_id": {"type": "string"},
                            "sku": {"type": "string"},
                            "product_title": {"type": "string"},
                            "author_name": {"type": "string"},
                            "rating": {"type": "integer", "minimum": 1, "maximum": 5},
                            "comment": {"type": "string"},
                            "reviewed_at": {
                                "type": "string",
                                "description": "Original review date in ISO format.",
                            },
                            "source_url": {
                                "type": "string",
                                "description": "URL of the previous website page that shows this review.",
                            },
                            "external_id": {
                                "type": "string",
                                "description": "Optional stable id from the previous website.",
                            },
                        },
                        "required": ["author_name", "rating", "comment", "source_url"],
                    },
                }
            },
            "required": ["reviews"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    },
    {
        "name": "list_product_reviews",
        "description": (
            "List product_reviews rows for this store, including review id, customer_id, "
            "and testing_status_id. Use this before assign_review_customer."
        ),
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "assign_review_customer",
        "description": (
            "Set customer_id on one product review. Allowed only when the review has "
            "testing_status_id 0 and the customer has testing_status_id 0. "
            "The displayed author name then comes from that customer. "
            "Review text is not changed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "review_id": {"type": "string"},
                "customer_id": {"type": "string"},
            },
            "required": ["review_id", "customer_id"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    },
]


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = " ".join(data.split())
        if text:
            self.parts.append(text)


class ReviewImportMcpService(BaseService):
    """Imports previous-website reviews for one tenant. Never deletes stored reviews."""

    def __init__(self, db: Session, tenant_id: str):
        super().__init__(db)
        self.tenant_id = tenant_id
        self.reviews = ProductReviewService(db, tenant_id=tenant_id)

    def tool_definitions(self) -> list[dict[str, Any]]:
        return TOOL_DEFINITIONS

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        if name == "read_old_site_page":
            return self.read_old_site_page(str(args.get("url") or ""))
        if name == "list_imported_reviews":
            return self.list_imported_reviews()
        if name == "list_product_reviews":
            return self.list_product_reviews()
        if name == "assign_review_customer":
            try:
                return self.assign_review_customer(
                    str(args.get("review_id") or ""),
                    str(args.get("customer_id") or ""),
                )
            except AppError as exc:
                return {"error": exc.message}
        if name == "import_product_reviews":
            reviews = args.get("reviews")
            if not isinstance(reviews, list):
                return {"error": "reviews must be a list of historical review objects"}
            if len(reviews) > 100:
                return {"error": "Import at most 100 reviews per call"}
            try:
                return self.reviews.import_legacy_reviews(reviews)
            except AppError as exc:
                return {"error": exc.message}
        return {"error": f"Unknown tool: {name}"}

    def list_product_reviews(self) -> dict[str, Any]:
        """Return store product_reviews rows without changing stored text."""
        rows = [
            row
            for row in self.reviews.list_admin_reviews()
            if row.kind != "imported"
        ]
        return {
            "count": len(rows),
            "reviews": [
                {
                    "id": row.id,
                    "product_id": row.product_id,
                    "product_title": row.product_title,
                    "customer_id": row.customer_id,
                    "author_name": row.author_name,
                    "rating": row.rating,
                    "comment": row.comment,
                    "status_id": row.status_id,
                    "is_visible": row.is_visible,
                    "testing_status_id": row.testing_status_id,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
        }

    def assign_review_customer(self, review_id: str, customer_id: str) -> dict[str, Any]:
        """Attach a customer_id to a review whose testing_status_id is 0."""
        if not review_id or not customer_id:
            return {"error": "review_id and customer_id are required"}
        row = self.reviews.assign_customer(review_id, customer_id)
        return {
            "id": row.id,
            "customer_id": row.customer_id,
            "author_name": row.author_name,
            "testing_status_id": row.testing_status_id,
            "comment": row.comment,
        }

    def list_imported_reviews(self) -> dict[str, Any]:
        rows = [
            row
            for row in self.reviews.list_admin_reviews()
            if row.kind == "imported"
        ]
        return {
            "count": len(rows),
            "reviews": [
                {
                    "id": row.id,
                    "product_id": row.product_id,
                    "product_title": row.product_title,
                    "author_name": row.author_name,
                    "rating": row.rating,
                    "comment": row.comment,
                    "is_visible": row.is_visible,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ],
        }

    def read_old_site_page(self, url: str) -> dict[str, Any]:
        target = (url or "").strip()
        try:
            _assert_public_http_url(target)
        except AppError as exc:
            return {"error": exc.message}
        request = Request(target, headers={"User-Agent": "BinfrixReviewImport/1.0"})
        try:
            with urlopen(request, timeout=12) as response:
                raw = response.read(400_000)
                final_url = response.geturl()
        except URLError as exc:
            return {"error": f"Could not read the previous website: {exc.reason}"}
        except Exception:
            return {"error": "Could not read the previous website"}
        html = raw.decode("utf-8", "replace")
        parser = _VisibleTextParser()
        parser.feed(html)
        text = "\n".join(parser.parts)
        return {
            "url": final_url,
            "text": text[:12000],
            "truncated": len(text) > 12000,
        }


def _assert_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise AppError("Usa una URL http o https de la web anterior.")
    host = parsed.hostname
    if host in {"localhost", "127.0.0.1", "::1"}:
        raise AppError("La URL debe ser una página pública.")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise AppError("No se pudo resolver la web anterior.") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise AppError("La URL debe ser una página pública.")
