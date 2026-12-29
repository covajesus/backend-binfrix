"""Detect catalog offers from compare-at price or a regular-price note."""

from __future__ import annotations

import re

_REGULAR_PRICE = re.compile(r"precio\s+regular\s*:\s*[^\d]*([\d.,]+)", re.IGNORECASE)


def compare_at_price(price: int, stored_compare_at: int, description: str = "") -> int:
    """Return the regular price when it is higher than the selling price."""
    selling = int(price or 0)
    stored = int(stored_compare_at or 0)
    if stored > selling:
        return stored
    match = _REGULAR_PRICE.search(description or "")
    if not match:
        return 0
    digits = re.sub(r"[.,]", "", match.group(1) or "")
    parsed = int(digits or 0)
    return parsed if parsed > selling else 0


def asks_for_offers(query: str) -> bool:
    """True when the customer is asking about sales, discounts, or promotions."""
    text = (query or "").strip().lower()
    return any(token in text for token in ("oferta", "rebaja", "promocion", "promoción", "descuento"))
