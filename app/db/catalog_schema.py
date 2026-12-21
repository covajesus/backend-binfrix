"""Featured flag on catalog products."""

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_catalog_featured_column() -> list[str]:
    """Add catalog_products.is_featured when an existing database does not have it."""
    inspector = inspect(engine)
    if "catalog_products" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("catalog_products")}
    if "is_featured" in cols:
        return []

    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE catalog_products "
                "ADD COLUMN is_featured BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )
    return ["is_featured"]
