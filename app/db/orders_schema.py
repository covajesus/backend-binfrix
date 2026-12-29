"""Columnas de facturación en pedidos."""

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_order_billing_column() -> list[str]:
    inspector = inspect(engine)
    if "orders" not in inspector.get_table_names():
        return []

    cols = {c["name"] for c in inspector.get_columns("orders")}
    added: list[str] = []
    statements: list[tuple[str, str]] = []
    if "billing" not in cols:
        statements.append(("billing", "ALTER TABLE orders ADD COLUMN billing JSON NULL"))
    if "payment_method" not in cols:
        statements.append(
            (
                "payment_method",
                "ALTER TABLE orders ADD COLUMN payment_method VARCHAR(30) NOT NULL DEFAULT ''",
            )
        )
    if "payment_proof_url" not in cols:
        statements.append(
            (
                "payment_proof_url",
                "ALTER TABLE orders ADD COLUMN payment_proof_url VARCHAR(1024) NOT NULL DEFAULT ''",
            )
        )
    if statements:
        with engine.begin() as conn:
            for name, sql in statements:
                conn.execute(text(sql))
                added.append(name)

    with engine.begin() as conn:
        conn.execute(text("UPDATE orders SET billing = JSON_OBJECT() WHERE billing IS NULL"))

    return added
