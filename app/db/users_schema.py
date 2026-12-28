"""Add missing user session columns on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_user_columns() -> list[str]:
    """ALTER existing users tables; create_all does not add columns."""
    inspector = inspect(engine)
    if "users" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("users")}
    added: list[str] = []
    if "session_id" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN session_id VARCHAR(36) NULL"))
        added.append("session_id")
    return added
