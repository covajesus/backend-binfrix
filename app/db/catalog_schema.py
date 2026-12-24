"""Additive columns on catalog products for databases created before they existed."""

from sqlalchemy import inspect, text

from app.db.session import engine

_CATALOG_COLUMNS = {
    "is_featured": "BOOLEAN NOT NULL DEFAULT FALSE",
    "compare_at_price": "INTEGER NOT NULL DEFAULT 0",
}


def ensure_catalog_featured_column() -> list[str]:
    """Add missing catalog_products columns (is_featured, compare_at_price)."""
    inspector = inspect(engine)
    if "catalog_products" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("catalog_products")}
    added: list[str] = []
    with engine.begin() as conn:
        for name, ddl in _CATALOG_COLUMNS.items():
            if name in cols:
                continue
            conn.execute(text(f"ALTER TABLE catalog_products ADD COLUMN {name} {ddl}"))
            added.append(name)
    return added
