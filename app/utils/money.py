"""Format store money amounts for customer-facing labels."""

from __future__ import annotations


def format_money(amount: int | float | None, symbol: str = "") -> str:
    """Return a label such as 'L 1.000' with a space and dot thousands."""
    value = int(amount or 0)
    grouped = f"{abs(value):,}".replace(",", ".")
    sign = "-" if value < 0 else ""
    prefix = (symbol or "").strip()
    if prefix:
        return f"{sign}{prefix} {grouped}"
    return f"{sign}{grouped}"
