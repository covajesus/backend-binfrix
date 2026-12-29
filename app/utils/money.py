"""Format store money amounts for customer-facing labels."""

from __future__ import annotations


def thousands_separator(*, locale: str = "", currency: str = "", symbol: str = "") -> str:
    """Honduras uses a comma; Chile and most LatAm stores keep a dot."""
    code = (currency or "").strip().upper()
    loc = (locale or "").strip().lower()
    mark = (symbol or "").strip()
    if code == "HNL" or loc.startswith("es-hn") or mark == "L":
        return ","
    if code == "USD" or mark in {"US$", "USD"}:
        return ","
    return "."


def format_money(
    amount: int | float | None,
    symbol: str = "",
    *,
    locale: str = "",
    currency: str = "",
) -> str:
    """Return a label such as 'L 1,000' or '$ 1.000' with a space before the amount."""
    value = int(amount or 0)
    separator = thousands_separator(locale=locale, currency=currency, symbol=symbol)
    grouped = f"{abs(value):,}".replace(",", separator)
    sign = "-" if value < 0 else ""
    prefix = (symbol or "").strip()
    if prefix:
        return f"{sign}{prefix} {grouped}"
    return f"{sign}{grouped}"
