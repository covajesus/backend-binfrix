import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class StoreSettings(Base):
    __tablename__ = "store_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_store_settings_tenant"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="")
    whatsapp_phone: Mapped[str] = mapped_column(String(40), default="")
    whatsapp_catalog_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    whatsapp_waba_id: Mapped[str] = mapped_column(String(64), default="")
    whatsapp_phone_number_id: Mapped[str] = mapped_column(String(64), default="")
    whatsapp_catalog_id: Mapped[str] = mapped_column(String(64), default="")
    whatsapp_meta_access_token: Mapped[str] = mapped_column(Text, default="")
    whatsapp_cloud_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    whatsapp_app_id: Mapped[str] = mapped_column(String(64), default="")
    whatsapp_app_secret: Mapped[str] = mapped_column(Text, default="")
    whatsapp_verify_token: Mapped[str] = mapped_column(String(80), default="")
    whatsapp_bot_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    deepseek_api_key: Mapped[str] = mapped_column(Text, default="")
    product_mcp_token: Mapped[str] = mapped_column(String(80), default="")
    google_shopping_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    google_shopping_country: Mapped[str] = mapped_column(String(5), default="CL")
    google_shopping_language: Mapped[str] = mapped_column(String(5), default="es")
    google_shopping_currency: Mapped[str] = mapped_column(String(5), default="CLP")
    google_shopping_brand: Mapped[str] = mapped_column(String(120), default="")
    facebook_catalog_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    facebook_page_id: Mapped[str] = mapped_column(String(64), default="")
    instagram_shopping_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    facebook_messenger_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    instagram_messaging_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    facebook_page_access_token: Mapped[str] = mapped_column(Text, default="")
    instagram_account_id: Mapped[str] = mapped_column(String(64), default="")
    facebook_bot_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    instagram_bot_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    schedule: Mapped[str] = mapped_column(String(120), default="")
    support_label: Mapped[str] = mapped_column(String(120), default="")
    support_href: Mapped[str] = mapped_column(String(255), default="/help")
    contact_email: Mapped[str] = mapped_column(String(255), default="")
    store_url: Mapped[str] = mapped_column(String(500), default="")
    store_logo_url: Mapped[str] = mapped_column(Text, default="")
    store_favicon_url: Mapped[str] = mapped_column(Text, default="")
    seo_title: Mapped[str] = mapped_column(String(120), default="")
    seo_description: Mapped[str] = mapped_column(String(320), default="")
    seo_keywords: Mapped[str] = mapped_column(String(255), default="")
    storefront_template: Mapped[str] = mapped_column(String(40), default="sports")
    multilingual_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    default_locale: Mapped[str] = mapped_column(String(5), default="es")
    account_label: Mapped[str] = mapped_column(String(120), default="")
    account_href: Mapped[str] = mapped_column(String(255), default="/help")
    promo_messages: Mapped[list] = mapped_column(JSON, default=list)
    returns_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    returns_days: Mapped[int] = mapped_column(Integer, default=30)
    header_links: Mapped[list] = mapped_column(JSON, default=list)
    footer_links: Mapped[list] = mapped_column(JSON, default=list)
    social_links: Mapped[list] = mapped_column(JSON, default=list)
    theme_colors: Mapped[dict] = mapped_column(JSON, default=dict)
    payment_gateway_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_gateway_provider: Mapped[str] = mapped_column(String(40), default="")
    payment_gateway_merchant_id: Mapped[str] = mapped_column(String(40), default="")
    payment_gateway_api_key: Mapped[str] = mapped_column(String(255), default="")
    payment_gateway_environment: Mapped[str] = mapped_column(String(20), default="sandbox")
    payment_country: Mapped[str] = mapped_column(String(5), default="CL")
    currency_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("currencies.id"), nullable=True, index=True
    )
    payment_methods: Mapped[dict] = mapped_column(JSON, default=dict)
    shipping_amount: Mapped[int] = mapped_column(Integer, default=4990, nullable=False)
    promo_popup_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    promo_popup_duration_seconds: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    promo_popup_interval_min_seconds: Mapped[int] = mapped_column(Integer, default=20, nullable=False)
    promo_popup_interval_max_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    promo_popup_position: Mapped[str] = mapped_column(String(20), default="bottom-left", nullable=False)
    promo_popup_messages: Mapped[list] = mapped_column(JSON, default=list)
    billing_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    billing_country: Mapped[str] = mapped_column(String(5), default="CL")
    billing_provider: Mapped[str] = mapped_column(String(40), default="")
    billing_api_key: Mapped[str] = mapped_column(String(255), default="")
    billing_username: Mapped[str] = mapped_column(String(255), default="")
    billing_branch: Mapped[str] = mapped_column(String(120), default="Casa Matriz")
    billing_emitter_rut: Mapped[str] = mapped_column(String(20), default="")
    billing_emitter_name: Mapped[str] = mapped_column(String(255), default="")
    billing_emitter_activity: Mapped[str] = mapped_column(String(255), default="")
    billing_emitter_address: Mapped[str] = mapped_column(String(255), default="")
    billing_emitter_commune: Mapped[str] = mapped_column(String(120), default="")
    billing_emitter_city: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
