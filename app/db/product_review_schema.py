"""Add moderation columns to existing product_reviews without rewriting review content."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def _add_missing_columns(table: str, statements: dict[str, str]) -> list[str]:
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return []
    cols = {column["name"] for column in inspector.get_columns(table)}
    added: list[str] = []
    for name, statement in statements.items():
        if name in cols:
            continue
        with engine.begin() as conn:
            conn.execute(text(statement))
        added.append(f"{table}.{name}")
    return added


def ensure_product_review_columns() -> list[str]:
    """ALTER existing review tables. Existing rows keep their stored text and ratings."""
    added = _add_missing_columns(
        "product_reviews",
        {
            # Historical rows were already public, so the column default keeps them approved.
            "status": "ALTER TABLE product_reviews ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'approved'",
            "is_visible": "ALTER TABLE product_reviews ADD COLUMN is_visible TINYINT(1) NOT NULL DEFAULT 1",
            "testing_status_id": (
                "ALTER TABLE product_reviews ADD COLUMN testing_status_id TINYINT(1) NOT NULL DEFAULT 0"
            ),
        },
    )
    added.extend(
        _add_missing_columns(
            "imported_product_reviews",
            {
                "testing_status_id": (
                    "ALTER TABLE imported_product_reviews "
                    "ADD COLUMN testing_status_id TINYINT(1) NOT NULL DEFAULT 0"
                ),
            },
        )
    )
    added.extend(
        _add_missing_columns(
            "product_review_examples",
            {
                "testing_status_id": (
                    "ALTER TABLE product_review_examples "
                    "ADD COLUMN testing_status_id TINYINT(1) NOT NULL DEFAULT 1"
                ),
            },
        )
    )
    if "product_review_examples.testing_status_id" in added:
        with engine.begin() as conn:
            conn.execute(text("UPDATE product_review_examples SET testing_status_id = 1"))
    return added
