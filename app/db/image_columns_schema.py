"""Widen image columns so previously stored inline images are not truncated."""

from sqlalchemy import inspect, text

from app.db.session import engine, is_sqlite

IMAGE_COLUMNS = [
    ("sliders", "image_url"),
    ("categories", "image_url"),
    ("store_settings", "store_logo_url"),
    ("store_settings", "store_favicon_url"),
    ("blog_posts", "cover_image_url"),
    ("seo_pages", "og_image_url"),
    ("custom_storefront_templates", "preview_image"),
    ("landing_pages", "hero_image_url"),
]


def ensure_image_columns_capacity() -> None:
    """Change image text columns to LONGTEXT on MySQL."""
    if is_sqlite:
        return
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, column in IMAGE_COLUMNS:
            if table not in tables:
                continue
            columns = {item["name"]: item for item in inspector.get_columns(table)}
            current = columns.get(column)
            if current is None:
                continue
            if "LONGTEXT" in str(current["type"]).upper():
                continue
            nullable = "NULL" if current.get("nullable", True) else "NOT NULL"
            conn.execute(text(f"ALTER TABLE {table} MODIFY COLUMN {column} LONGTEXT {nullable}"))
