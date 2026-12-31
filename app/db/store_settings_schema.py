"""Añade columnas faltantes en store_settings (MySQL / tablas ya existentes)."""

from __future__ import annotations

from sqlalchemy import inspect, text

from app.db.session import engine


def _migrate_legacy_webpay_columns(cols: set[str]) -> None:
    if "webpay_enabled" not in cols or "payment_gateway_enabled" not in cols:
        return

    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE store_settings SET "
                "payment_gateway_enabled = webpay_enabled "
                "WHERE payment_gateway_enabled = 0 AND webpay_enabled = 1"
            )
        )
        conn.execute(
            text(
                "UPDATE store_settings SET "
                "payment_gateway_provider = 'transbank_cl' "
                "WHERE payment_gateway_provider = '' AND webpay_enabled = 1"
            )
        )
        conn.execute(
            text(
                "UPDATE store_settings SET "
                "payment_gateway_merchant_id = webpay_commerce_code "
                "WHERE payment_gateway_merchant_id = '' "
                "AND webpay_commerce_code IS NOT NULL AND webpay_commerce_code != ''"
            )
        )
        conn.execute(
            text(
                "UPDATE store_settings SET "
                "payment_gateway_api_key = webpay_api_key "
                "WHERE payment_gateway_api_key = '' "
                "AND webpay_api_key IS NOT NULL AND webpay_api_key != ''"
            )
        )
        conn.execute(
            text(
                "UPDATE store_settings SET "
                "payment_gateway_environment = webpay_environment "
                "WHERE payment_gateway_environment = 'sandbox' "
                "AND webpay_environment IS NOT NULL AND webpay_environment != ''"
            )
        )


def ensure_store_settings_columns() -> list[str]:
    """ALTER TABLE para columnas nuevas; create_all no modifica tablas existentes."""
    inspector = inspect(engine)
    if "store_settings" not in inspector.get_table_names():
        return []

    cols = {c["name"] for c in inspector.get_columns("store_settings")}
    added: list[str] = []

    pending: list[tuple[str, str]] = []
    if "storefront_template" not in cols:
        pending.append(
            (
                "storefront_template",
                "ALTER TABLE store_settings "
                "ADD COLUMN storefront_template VARCHAR(40) NOT NULL DEFAULT 'sports'",
            )
        )
    if "multilingual_enabled" not in cols:
        pending.append(
            (
                "multilingual_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN multilingual_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "default_locale" not in cols:
        pending.append(
            (
                "default_locale",
                "ALTER TABLE store_settings "
                "ADD COLUMN default_locale VARCHAR(5) NOT NULL DEFAULT 'es'",
            )
        )
    if "account_label" not in cols:
        pending.append(
            (
                "account_label",
                "ALTER TABLE store_settings ADD COLUMN account_label VARCHAR(120) NOT NULL DEFAULT ''",
            )
        )
    if "account_href" not in cols:
        pending.append(
            (
                "account_href",
                "ALTER TABLE store_settings ADD COLUMN account_href VARCHAR(255) NOT NULL DEFAULT '/help'",
            )
        )
    if "promo_messages" not in cols:
        pending.append(
            (
                "promo_messages",
                "ALTER TABLE store_settings ADD COLUMN promo_messages JSON NULL",
            )
        )
    if "header_links" not in cols:
        pending.append(
            (
                "header_links",
                "ALTER TABLE store_settings ADD COLUMN header_links JSON NULL",
            )
        )
    if "footer_links" not in cols:
        pending.append(
            (
                "footer_links",
                "ALTER TABLE store_settings ADD COLUMN footer_links JSON NULL",
            )
        )
    if "currency_id" not in cols:
        pending.append(
            (
                "currency_id",
                "ALTER TABLE store_settings ADD COLUMN currency_id VARCHAR(36) NULL",
            )
        )
    if "store_logo_url" not in cols:
        pending.append(
            (
                "store_logo_url",
                "ALTER TABLE store_settings ADD COLUMN store_logo_url TEXT NULL",
            )
        )
    if "store_favicon_url" not in cols:
        pending.append(
            (
                "store_favicon_url",
                "ALTER TABLE store_settings ADD COLUMN store_favicon_url TEXT NULL",
            )
        )
    if "seo_title" not in cols:
        pending.append(
            (
                "seo_title",
                "ALTER TABLE store_settings ADD COLUMN seo_title VARCHAR(120) NOT NULL DEFAULT ''",
            )
        )
    if "seo_description" not in cols:
        pending.append(
            (
                "seo_description",
                "ALTER TABLE store_settings ADD COLUMN seo_description VARCHAR(320) NOT NULL DEFAULT ''",
            )
        )
    if "seo_keywords" not in cols:
        pending.append(
            (
                "seo_keywords",
                "ALTER TABLE store_settings ADD COLUMN seo_keywords VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "theme_colors" not in cols:
        pending.append(
            (
                "theme_colors",
                "ALTER TABLE store_settings ADD COLUMN theme_colors JSON NULL",
            )
        )
    if "payment_gateway_enabled" not in cols:
        pending.append(
            (
                "payment_gateway_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_gateway_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "payment_gateway_provider" not in cols:
        pending.append(
            (
                "payment_gateway_provider",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_gateway_provider VARCHAR(40) NOT NULL DEFAULT ''",
            )
        )
    if "payment_gateway_merchant_id" not in cols:
        pending.append(
            (
                "payment_gateway_merchant_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_gateway_merchant_id VARCHAR(40) NOT NULL DEFAULT ''",
            )
        )
    if "payment_gateway_api_key" not in cols:
        pending.append(
            (
                "payment_gateway_api_key",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_gateway_api_key VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "payment_gateway_environment" not in cols:
        pending.append(
            (
                "payment_gateway_environment",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_gateway_environment VARCHAR(20) NOT NULL DEFAULT 'sandbox'",
            )
        )
    if "payment_country" not in cols:
        pending.append(
            (
                "payment_country",
                "ALTER TABLE store_settings "
                "ADD COLUMN payment_country VARCHAR(5) NOT NULL DEFAULT 'CL'",
            )
        )
    if "payment_methods" not in cols:
        pending.append(
            (
                "payment_methods",
                "ALTER TABLE store_settings ADD COLUMN payment_methods JSON NULL",
            )
        )

    if "billing_enabled" not in cols:
        pending.append(
            (
                "billing_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "billing_country" not in cols:
        pending.append(
            (
                "billing_country",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_country VARCHAR(5) NOT NULL DEFAULT 'CL'",
            )
        )
    if "billing_provider" not in cols:
        pending.append(
            (
                "billing_provider",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_provider VARCHAR(40) NOT NULL DEFAULT ''",
            )
        )
    if "billing_api_key" not in cols:
        pending.append(
            (
                "billing_api_key",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_api_key VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "billing_username" not in cols:
        pending.append(
            (
                "billing_username",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_username VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "billing_branch" not in cols:
        pending.append(
            (
                "billing_branch",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_branch VARCHAR(120) NOT NULL DEFAULT 'Casa Matriz'",
            )
        )
    if "billing_emitter_rut" not in cols:
        pending.append(
            (
                "billing_emitter_rut",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_rut VARCHAR(20) NOT NULL DEFAULT ''",
            )
        )
    if "billing_emitter_name" not in cols:
        pending.append(
            (
                "billing_emitter_name",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_name VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "billing_emitter_activity" not in cols:
        pending.append(
            (
                "billing_emitter_activity",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_activity VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "billing_emitter_address" not in cols:
        pending.append(
            (
                "billing_emitter_address",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_address VARCHAR(255) NOT NULL DEFAULT ''",
            )
        )
    if "billing_emitter_commune" not in cols:
        pending.append(
            (
                "billing_emitter_commune",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_commune VARCHAR(120) NOT NULL DEFAULT ''",
            )
        )
    if "returns_enabled" not in cols:
        pending.append(
            (
                "returns_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN returns_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "returns_days" not in cols:
        pending.append(
            (
                "returns_days",
                "ALTER TABLE store_settings "
                "ADD COLUMN returns_days INT NOT NULL DEFAULT 30",
            )
        )
    if "billing_emitter_city" not in cols:
        pending.append(
            (
                "billing_emitter_city",
                "ALTER TABLE store_settings "
                "ADD COLUMN billing_emitter_city VARCHAR(120) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_phone" not in cols:
        pending.append(
            (
                "whatsapp_phone",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_phone VARCHAR(40) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_catalog_enabled" not in cols:
        pending.append(
            (
                "whatsapp_catalog_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_catalog_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "whatsapp_waba_id" not in cols:
        pending.append(
            (
                "whatsapp_waba_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_waba_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_phone_number_id" not in cols:
        pending.append(
            (
                "whatsapp_phone_number_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_phone_number_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_catalog_id" not in cols:
        pending.append(
            (
                "whatsapp_catalog_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_catalog_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_meta_access_token" not in cols:
        pending.append(
            (
                "whatsapp_meta_access_token",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_meta_access_token TEXT NULL",
            )
        )
    if "whatsapp_cloud_enabled" not in cols:
        pending.append(
            (
                "whatsapp_cloud_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_cloud_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "whatsapp_app_id" not in cols:
        pending.append(
            (
                "whatsapp_app_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_app_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_app_secret" not in cols:
        pending.append(
            (
                "whatsapp_app_secret",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_app_secret TEXT NULL",
            )
        )
    if "whatsapp_verify_token" not in cols:
        pending.append(
            (
                "whatsapp_verify_token",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_verify_token VARCHAR(80) NOT NULL DEFAULT ''",
            )
        )
    if "whatsapp_bot_enabled" not in cols:
        pending.append(
            (
                "whatsapp_bot_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN whatsapp_bot_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "deepseek_api_key" not in cols:
        pending.append(
            (
                "deepseek_api_key",
                "ALTER TABLE store_settings "
                "ADD COLUMN deepseek_api_key TEXT NULL",
            )
        )
    if "product_mcp_token" not in cols:
        pending.append(
            (
                "product_mcp_token",
                "ALTER TABLE store_settings "
                "ADD COLUMN product_mcp_token VARCHAR(80) NOT NULL DEFAULT ''",
            )
        )
    if "google_shopping_enabled" not in cols:
        pending.append(
            (
                "google_shopping_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN google_shopping_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "google_shopping_country" not in cols:
        pending.append(
            (
                "google_shopping_country",
                "ALTER TABLE store_settings "
                "ADD COLUMN google_shopping_country VARCHAR(5) NOT NULL DEFAULT 'CL'",
            )
        )
    if "google_shopping_language" not in cols:
        pending.append(
            (
                "google_shopping_language",
                "ALTER TABLE store_settings "
                "ADD COLUMN google_shopping_language VARCHAR(5) NOT NULL DEFAULT 'es'",
            )
        )
    if "google_shopping_currency" not in cols:
        pending.append(
            (
                "google_shopping_currency",
                "ALTER TABLE store_settings "
                "ADD COLUMN google_shopping_currency VARCHAR(5) NOT NULL DEFAULT 'CLP'",
            )
        )
    if "google_shopping_brand" not in cols:
        pending.append(
            (
                "google_shopping_brand",
                "ALTER TABLE store_settings "
                "ADD COLUMN google_shopping_brand VARCHAR(120) NOT NULL DEFAULT ''",
            )
        )
    if "facebook_catalog_enabled" not in cols:
        pending.append(
            (
                "facebook_catalog_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN facebook_catalog_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "facebook_page_id" not in cols:
        pending.append(
            (
                "facebook_page_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN facebook_page_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "shipping_amount" not in cols:
        pending.append(
            (
                "shipping_amount",
                "ALTER TABLE store_settings "
                "ADD COLUMN shipping_amount INT NOT NULL DEFAULT 4990",
            )
        )

    if "instagram_shopping_enabled" not in cols:
        pending.append(
            (
                "instagram_shopping_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN instagram_shopping_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )

    if "facebook_messenger_enabled" not in cols:
        pending.append(
            (
                "facebook_messenger_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN facebook_messenger_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "instagram_messaging_enabled" not in cols:
        pending.append(
            (
                "instagram_messaging_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN instagram_messaging_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "facebook_page_access_token" not in cols:
        pending.append(
            (
                "facebook_page_access_token",
                "ALTER TABLE store_settings "
                "ADD COLUMN facebook_page_access_token TEXT NULL",
            )
        )
    if "instagram_account_id" not in cols:
        pending.append(
            (
                "instagram_account_id",
                "ALTER TABLE store_settings "
                "ADD COLUMN instagram_account_id VARCHAR(64) NOT NULL DEFAULT ''",
            )
        )
    if "facebook_bot_enabled" not in cols:
        pending.append(
            (
                "facebook_bot_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN facebook_bot_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )
    if "instagram_bot_enabled" not in cols:
        pending.append(
            (
                "instagram_bot_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN instagram_bot_enabled TINYINT(1) NOT NULL DEFAULT 0",
            )
        )

    if "promo_popup_enabled" not in cols:
        pending.append(
            (
                "promo_popup_enabled",
                "ALTER TABLE store_settings "
                "ADD COLUMN promo_popup_enabled TINYINT(1) NOT NULL DEFAULT 1",
            )
        )
    if "promo_popup_duration_seconds" not in cols:
        pending.append(
            (
                "promo_popup_duration_seconds",
                "ALTER TABLE store_settings "
                "ADD COLUMN promo_popup_duration_seconds INT NOT NULL DEFAULT 6",
            )
        )
    if "promo_popup_interval_min_seconds" not in cols:
        pending.append(
            (
                "promo_popup_interval_min_seconds",
                "ALTER TABLE store_settings "
                "ADD COLUMN promo_popup_interval_min_seconds INT NOT NULL DEFAULT 10",
            )
        )
    if "promo_popup_interval_max_seconds" not in cols:
        pending.append(
            (
                "promo_popup_interval_max_seconds",
                "ALTER TABLE store_settings "
                "ADD COLUMN promo_popup_interval_max_seconds INT NOT NULL DEFAULT 30",
            )
        )
    if "promo_popup_position" not in cols:
        pending.append(
            (
                "promo_popup_position",
                "ALTER TABLE store_settings "
                "ADD COLUMN promo_popup_position VARCHAR(20) NOT NULL DEFAULT 'bottom-left'",
            )
        )
    if "promo_popup_messages" not in cols:
        pending.append(
            (
                "promo_popup_messages",
                "ALTER TABLE store_settings ADD COLUMN promo_popup_messages JSON NULL",
            )
        )

    smtp_columns = {
        "smtp_host": "ALTER TABLE store_settings ADD COLUMN smtp_host VARCHAR(255) NOT NULL DEFAULT ''",
        "smtp_port": "ALTER TABLE store_settings ADD COLUMN smtp_port INT NOT NULL DEFAULT 587",
        "smtp_user": "ALTER TABLE store_settings ADD COLUMN smtp_user VARCHAR(255) NOT NULL DEFAULT ''",
        "smtp_password": "ALTER TABLE store_settings ADD COLUMN smtp_password TEXT NULL",
        "smtp_from": "ALTER TABLE store_settings ADD COLUMN smtp_from VARCHAR(255) NOT NULL DEFAULT ''",
        "smtp_use_tls": "ALTER TABLE store_settings ADD COLUMN smtp_use_tls TINYINT(1) NOT NULL DEFAULT 1",
    }
    for name, sql in smtp_columns.items():
        if name not in cols:
            pending.append((name, sql))

    if not pending:
        _migrate_legacy_webpay_columns(cols)
        return added

    with engine.begin() as conn:
        for name, sql in pending:
            conn.execute(text(sql))
            added.append(name)

    cols.update(added)
    _migrate_legacy_webpay_columns(cols)

    # JSON columns sin DEFAULT en MySQL: rellenar vacíos
    with engine.begin() as conn:
        if "promo_messages" in added or "promo_messages" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET promo_messages = '[]' "
                    "WHERE promo_messages IS NULL"
                )
            )
        if "header_links" in added or "header_links" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET header_links = '[]' "
                    "WHERE header_links IS NULL"
                )
            )
        if "footer_links" in added or "footer_links" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET footer_links = '[]' "
                    "WHERE footer_links IS NULL"
                )
            )
        if "theme_colors" in added or "theme_colors" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET theme_colors = '{}' "
                    "WHERE theme_colors IS NULL"
                )
            )
        if "payment_methods" in added or "payment_methods" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET payment_methods = '{}' "
                    "WHERE payment_methods IS NULL"
                )
            )
        if "promo_popup_messages" in added or "promo_popup_messages" in cols:
            conn.execute(
                text(
                    "UPDATE store_settings SET promo_popup_messages = '[]' "
                    "WHERE promo_popup_messages IS NULL"
                )
            )

    return added
