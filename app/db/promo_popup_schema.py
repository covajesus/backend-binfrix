"""Ensure the promo popup table exists and stores title, comment, and photo."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.base import Base
from app.db.session import engine


def ensure_promo_popup_table() -> list[str]:
    """Create promo_popups and add title, comment, and photo columns when missing."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    changed: list[str] = []
    if "promo_popups" not in tables:
        from app import models  # noqa: F401

        Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables["promo_popups"]])
        return ["promo_popups"]

    columns = {column["name"] for column in inspector.get_columns("promo_popups")}
    statements = []
    if "title" not in columns:
        statements.append("ALTER TABLE promo_popups ADD COLUMN title VARCHAR(255) NOT NULL DEFAULT ''")
        changed.append("title")
    if "comment" not in columns:
        statements.append("ALTER TABLE promo_popups ADD COLUMN comment VARCHAR(280) NOT NULL DEFAULT ''")
        changed.append("comment")
    if "image_url" not in columns:
        statements.append("ALTER TABLE promo_popups ADD COLUMN image_url TEXT NULL")
        changed.append("image_url")
    if not statements:
        return []
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        if "product_name" in columns:
            connection.execute(
                text("UPDATE promo_popups SET title = product_name WHERE title = '' OR title IS NULL")
            )
        if "message" in columns:
            connection.execute(
                text("UPDATE promo_popups SET comment = message WHERE comment = '' OR comment IS NULL")
            )
    return changed
