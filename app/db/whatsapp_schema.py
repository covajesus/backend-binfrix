"""Add missing WhatsApp conversation columns on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_whatsapp_columns() -> list[str]:
    """ALTER existing WhatsApp tables; create_all does not add columns."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    added: list[str] = []
    statements: list[tuple[str, str]] = []
    if "whatsapp_conversations" in tables:
        cols = {column["name"] for column in inspector.get_columns("whatsapp_conversations")}
        if "needs_human" not in cols:
            statements.append(
                (
                    "needs_human",
                    "ALTER TABLE whatsapp_conversations "
                    "ADD COLUMN needs_human BOOLEAN NOT NULL DEFAULT 0",
                )
            )
        if "handoff_reason" not in cols:
            statements.append(
                (
                    "handoff_reason",
                    "ALTER TABLE whatsapp_conversations "
                    "ADD COLUMN handoff_reason VARCHAR(32) NOT NULL DEFAULT ''",
                )
            )
        if "bot_enabled" not in cols:
            statements.append(
                (
                    "bot_enabled",
                    "ALTER TABLE whatsapp_conversations "
                    "ADD COLUMN bot_enabled BOOLEAN NOT NULL DEFAULT 1",
                )
            )
        if "bot_solo_enabled" not in cols:
            statements.append(
                (
                    "bot_solo_enabled",
                    "ALTER TABLE whatsapp_conversations "
                    "ADD COLUMN bot_solo_enabled BOOLEAN NOT NULL DEFAULT 0",
                )
            )

    if "whatsapp_messages" in tables:
        message_cols = {column["name"] for column in inspector.get_columns("whatsapp_messages")}
        if "media_url" not in message_cols:
            statements.append(
                (
                    "media_url",
                    "ALTER TABLE whatsapp_messages "
                    "ADD COLUMN media_url VARCHAR(1024) NOT NULL DEFAULT ''",
                )
            )

    if not statements:
        return []

    with engine.begin() as conn:
        for name, sql in statements:
            conn.execute(text(sql))
            added.append(name)
    return added
