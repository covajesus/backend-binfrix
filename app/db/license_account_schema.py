"""Add license billing columns and payment-proof tables on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_license_account_schema() -> list[str]:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    added: list[str] = []

    if "tenant_licenses" in tables:
        cols = {column["name"] for column in inspector.get_columns("tenant_licenses")}
        if "monthly_amount" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE tenant_licenses "
                        "ADD COLUMN monthly_amount INTEGER NOT NULL DEFAULT 0"
                    )
                )
            added.append("monthly_amount")

    if "platform_products" in tables:
        cols = {column["name"] for column in inspector.get_columns("platform_products")}
        if "monthly_amount" not in cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE platform_products "
                        "ADD COLUMN monthly_amount INTEGER NOT NULL DEFAULT 0"
                    )
                )
            added.append("platform_products.monthly_amount")

    return added
