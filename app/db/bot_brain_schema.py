"""Add per-channel columns to the stored agent prompt and FAQ tables."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def _index_names(inspector, table: str) -> set[str]:
    names = {item.get("name") for item in inspector.get_unique_constraints(table) if item.get("name")}
    names.update(item.get("name") for item in inspector.get_indexes(table) if item.get("name"))
    return names


def _tenant_only_unique_names(inspector, table: str) -> list[str]:
    names: list[str] = []
    for item in inspector.get_unique_constraints(table):
        columns = list(item.get("column_names") or [])
        name = item.get("name")
        if name and columns == ["tenant_id"]:
            names.append(name)
    for item in inspector.get_indexes(table):
        columns = list(item.get("column_names") or [])
        name = item.get("name")
        if name and item.get("unique") and columns == ["tenant_id"] and name not in names:
            names.append(name)
    return names


def ensure_bot_brain_columns() -> list[str]:
    """Keep one prompt and FAQ set for WhatsApp, Facebook, and Instagram."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    added: list[str] = []
    dialect = engine.dialect.name

    if "whatsapp_bot_prompts" in tables:
        prompt_cols = {column["name"] for column in inspector.get_columns("whatsapp_bot_prompts")}
        if "channel" not in prompt_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE whatsapp_bot_prompts "
                        "ADD COLUMN channel VARCHAR(20) NOT NULL DEFAULT 'whatsapp'"
                    )
                )
            added.append("prompt_channel")
            inspector = inspect(engine)

        for old_name in _tenant_only_unique_names(inspector, "whatsapp_bot_prompts"):
            drop_sql = (
                f"DROP INDEX {old_name}"
                if dialect == "sqlite"
                else f"ALTER TABLE whatsapp_bot_prompts DROP INDEX {old_name}"
            )
            with engine.begin() as conn:
                conn.execute(text(drop_sql))
            added.append(f"drop_{old_name}")
            inspector = inspect(engine)

        names = _index_names(inspector, "whatsapp_bot_prompts")
        if "uq_whatsapp_bot_prompts_tenant_channel" not in names:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "CREATE UNIQUE INDEX uq_whatsapp_bot_prompts_tenant_channel "
                        "ON whatsapp_bot_prompts (tenant_id, channel)"
                    )
                )
            added.append("prompt_tenant_channel_unique")

    if "whatsapp_bot_faqs" in tables:
        faq_cols = {column["name"] for column in inspector.get_columns("whatsapp_bot_faqs")}
        if "channel" not in faq_cols:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE whatsapp_bot_faqs "
                        "ADD COLUMN channel VARCHAR(20) NOT NULL DEFAULT 'whatsapp'"
                    )
                )
            added.append("faq_channel")

    return added
