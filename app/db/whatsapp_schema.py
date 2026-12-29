"""Add missing WhatsApp conversation columns on existing databases."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def ensure_whatsapp_columns() -> list[str]:
    """ALTER existing whatsapp_conversations tables; create_all does not add columns."""
    inspector = inspect(engine)
    if "whatsapp_conversations" not in inspector.get_table_names():
        return []

    cols = {column["name"] for column in inspector.get_columns("whatsapp_conversations")}
    added: list[str] = []
    statements: list[tuple[str, str]] = []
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

    if not statements:
        return []

    with engine.begin() as conn:
        for name, sql in statements:
            conn.execute(text(sql))
            added.append(name)
    return added
