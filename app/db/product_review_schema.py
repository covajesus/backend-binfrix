"""Keep product review tables aligned without rewriting stored review text."""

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


def _drop_product_review_customer_id() -> bool:
    inspector = inspect(engine)
    if "product_reviews" not in inspector.get_table_names():
        return False
    cols = {column["name"] for column in inspector.get_columns("product_reviews")}
    if "customer_id" not in cols:
        return False
    with engine.begin() as conn:
        for foreign_key in inspector.get_foreign_keys("product_reviews"):
            if "customer_id" not in foreign_key.get("constrained_columns", []):
                continue
            name = foreign_key.get("name")
            if name:
                conn.execute(text(f"ALTER TABLE product_reviews DROP FOREIGN KEY `{name}`"))
        conn.execute(text("ALTER TABLE product_reviews DROP COLUMN customer_id"))
    return True


def _drop_product_review_examples() -> bool:
    inspector = inspect(engine)
    if "product_review_examples" not in inspector.get_table_names():
        return False
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE product_review_examples"))
    return True


def _replace_review_status_with_status_id() -> list[str]:
    """Store review moderation as status_id: 0 pending, 1 approved, 2 rejected."""
    inspector = inspect(engine)
    if "product_reviews" not in inspector.get_table_names():
        return []
    cols = {column["name"] for column in inspector.get_columns("product_reviews")}
    changed: list[str] = []
    if "status_id" not in cols:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE product_reviews "
                    "ADD COLUMN status_id TINYINT NOT NULL DEFAULT 0"
                )
            )
        changed.append("product_reviews.status_id")
        cols.add("status_id")
    if "status" in cols and "status_id" in cols:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE product_reviews
                    SET status_id = CASE
                        WHEN status = 'approved' OR status = '1' THEN 1
                        WHEN status = 'rejected' OR status = '2' THEN 2
                        ELSE 0
                    END
                    """
                )
            )
            conn.execute(text("ALTER TABLE product_reviews DROP COLUMN status"))
        changed.append("product_reviews.status.dropped")
    return changed


def ensure_product_review_columns() -> list[str]:
    """ALTER existing review tables. Existing rows keep their stored text and ratings."""
    added = _add_missing_columns(
        "product_reviews",
        {
            "is_visible": "ALTER TABLE product_reviews ADD COLUMN is_visible TINYINT(1) NOT NULL DEFAULT 1",
            "testing_status_id": (
                "ALTER TABLE product_reviews ADD COLUMN testing_status_id TINYINT(1) NOT NULL DEFAULT 0"
            ),
            "status_id": "ALTER TABLE product_reviews ADD COLUMN status_id TINYINT NOT NULL DEFAULT 0",
        },
    )
    added.extend(_replace_review_status_with_status_id())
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
    if _drop_product_review_customer_id():
        added.append("product_reviews.customer_id.dropped")
    if _drop_product_review_examples():
        added.append("product_review_examples.dropped")
    return added
