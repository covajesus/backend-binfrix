"""Add missing payment proof columns on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_payment_columns() -> list[str]:
    """ALTER existing payments tables; create_all does not add columns."""
    inspector = inspect(engine)
    if "payments" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("payments")}
    added: list[str] = []
    if "proof_url" not in cols:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE payments "
                    "ADD COLUMN proof_url VARCHAR(1024) NOT NULL DEFAULT ''"
                )
            )
        added.append("proof_url")
    return added
