"""Canonical storefront order statuses and Spanish customer labels."""

ORDER_PROCESSING = "processing"
ORDER_CONFIRMED = "confirmed"
ORDER_SHIPPED = "shipped"
ORDER_DELIVERED = "delivered"
ORDER_CANCELLED = "cancelled"

ORDER_STATUS_LABELS = {
    "pending": "En proceso",
    ORDER_PROCESSING: "En proceso",
    ORDER_CONFIRMED: "Confirmado",
    ORDER_SHIPPED: "En Despacho",
    ORDER_DELIVERED: "Finalizado",
    ORDER_CANCELLED: "Cancelado",
}

PUBLIC_ORDER_STATUSES = (
    ORDER_PROCESSING,
    ORDER_CONFIRMED,
    ORDER_SHIPPED,
    ORDER_DELIVERED,
)


def normalize_order_status(status: str | None) -> str:
    """Map legacy pending orders onto the En proceso step."""
    value = (status or "").strip().lower()
    if value in {"", "pending"}:
        return ORDER_PROCESSING
    return value


def order_status_label(status: str | None) -> str:
    """Return the customer-facing Spanish label for an order status."""
    return ORDER_STATUS_LABELS.get(normalize_order_status(status), status or "")
