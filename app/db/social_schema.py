"""Ensure Facebook and Instagram inbox tables exist on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect

from app.db.base import Base
from app.db.session import engine


def ensure_social_tables() -> list[str]:
    """Create social inbox tables when create_all has not run yet."""
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    needed = [name for name in ("social_conversations", "social_messages") if name not in existing]
    if not needed:
        return []
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[name] for name in needed])
    return needed
