"""Add moderation columns to existing product_reviews without rewriting review content."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_product_review_columns() -> list[str]:
    """ALTER existing review tables. Existing rows keep their stored text and ratings."""
    inspector = inspect(engine)
    if "product_reviews" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("product_reviews")}
    added: list[str] = []
    statements = {
        # Historical rows were already public, so the column default keeps them approved.
        "status": "ALTER TABLE product_reviews ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'approved'",
        "is_visible": "ALTER TABLE product_reviews ADD COLUMN is_visible TINYINT(1) NOT NULL DEFAULT 1",
    }
    for name, statement in statements.items():
        if name in cols:
            continue
        with engine.begin() as conn:
            conn.execute(text(statement))
        added.append(name)
    return added
