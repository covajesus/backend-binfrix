from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


ALLOWED_SOCIAL_IDS = frozenset({"instagram", "facebook", "x", "youtube"})
ALLOWED_STOREFRONT_TEMPLATES = frozenset({"lamora", "hanic"})
ALLOWED_LOCALES = frozenset({"es", "en"})
ALLOWED_PAYMENT_GATEWAY_ENVIRONMENTS = frozenset({"sandbox", "production"})
ALLOWED_PAYMENT_COUNTRIES = frozenset({"CL", "VE", "CO", "HN"})
ALLOWED_BILLING_COUNTRIES = frozenset({"CL", "CO", "PE", "VE"})
ALLOWED_PROMO_POPUP_POSITIONS = frozenset(
    {"bottom-left", "bottom-right", "top-left", "top-right"}
)
DEFAULT_PROMO_POPUP_MESSAGES = [
    "🔥 Nuestra selección de hoy.",
    "🛍️ Descubre este producto.",
    "❤️ Un favorito de nuestro equipo.",
    "✨ Dale un nuevo estilo a tu habitación.",
    "👀 ¿Ya viste {product}?",
]


class SocialLink(BaseModel):
    id: str = Field(min_length=1, max_length=30)
    label: str = Field(min_length=1, max_length=80)
    href: str = Field(min_length=1, max_length=500)
    show_in_header: bool = False
    show_in_footer: bool = False


class HeaderNavLink(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    href: str = Field(min_length=1, max_length=500)
    group: Literal["left", "right"] = "left"


class FooterNavLink(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    href: str = Field(min_length=1, max_length=500)
    column: Literal["shop", "info"] = "shop"


class StoreSettingsUpdate(BaseModel):
    phone: str | None = None
    whatsapp_phone: str | None = None
    whatsapp_catalog_enabled: bool | None = None
    whatsapp_waba_id: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_catalog_id: str | None = None
    whatsapp_meta_access_token: str | None = None
    whatsapp_cloud_enabled: bool | None = None
    whatsapp_app_id: str | None = None
    whatsapp_app_secret: str | None = None
    whatsapp_verify_token: str | None = None
    whatsapp_bot_enabled: bool | None = None
    deepseek_api_key: str | None = None
    google_shopping_enabled: bool | None = None
    google_shopping_country: str | None = None
    google_shopping_language: str | None = None
    google_shopping_currency: str | None = None
    google_shopping_brand: str | None = None
    facebook_catalog_enabled: bool | None = None
    facebook_page_id: str | None = None
    instagram_shopping_enabled: bool | None = None
    facebook_messenger_enabled: bool | None = None
    instagram_messaging_enabled: bool | None = None
    facebook_page_access_token: str | None = None
    instagram_account_id: str | None = None
    facebook_bot_enabled: bool | None = None
    instagram_bot_enabled: bool | None = None
    schedule: str | None = None
    support_label: str | None = None
    support_href: str | None = None
    contact_email: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    smtp_use_tls: bool | None = None
    store_url: str | None = None
    store_logo_url: str | None = None
    store_favicon_url: str | None = None
    seo_title: str | None = Field(default=None, max_length=120)
    seo_description: str | None = Field(default=None, max_length=320)
    seo_keywords: str | None = Field(default=None, max_length=255)
    storefront_template: str | None = None
    multilingual_enabled: bool | None = None
    default_locale: str | None = None
    account_label: str | None = None
    account_href: str | None = None
    promo_messages: list[str] | None = None
    returns_enabled: bool | None = None
    returns_days: int | None = Field(default=None, ge=1, le=365)
    header_links: list[HeaderNavLink] | None = None
    footer_links: list[FooterNavLink] | None = None
    social_links: list[SocialLink] | None = None
    theme_colors: dict[str, str] | None = None
    payment_gateway_enabled: bool | None = None
    payment_gateway_provider: str | None = None
    payment_gateway_merchant_id: str | None = None
    payment_gateway_api_key: str | None = None
    payment_gateway_environment: str | None = None
    payment_country: str | None = None
    currency_id: str | None = None
    payment_methods: dict | None = None
    shipping_amount: int | None = Field(default=None, ge=0)
    promo_popup_enabled: bool | None = None
    promo_popup_duration_seconds: int | None = Field(default=None, ge=3, le=20)
    promo_popup_interval_min_seconds: int | None = Field(default=None, ge=10, le=120)
    promo_popup_interval_max_seconds: int | None = Field(default=None, ge=10, le=180)
    promo_popup_position: str | None = None
    promo_popup_messages: list[str] | None = None
    billing_enabled: bool | None = None
    billing_country: str | None = None
    billing_provider: str | None = None
    billing_api_key: str | None = None
    billing_username: str | None = None
    billing_branch: str | None = None
    billing_emitter_rut: str | None = None
    billing_emitter_name: str | None = None
    billing_emitter_activity: str | None = None
    billing_emitter_address: str | None = None
    billing_emitter_commune: str | None = None
    billing_emitter_city: str | None = None


class StoreSettingsOut(BaseModel):
    phone: str
    phone_href: str
    whatsapp_phone: str = ""
    whatsapp_href: str = ""
    whatsapp_catalog_enabled: bool = False
    whatsapp_waba_id: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_catalog_id: str = ""
    whatsapp_meta_access_token_configured: bool = False
    whatsapp_catalog_ready: bool = False
    whatsapp_cloud_enabled: bool = False
    whatsapp_app_id: str = ""
    whatsapp_app_secret_configured: bool = False
    whatsapp_verify_token: str = ""
    whatsapp_webhook_url: str = ""
    whatsapp_inbox_ready: bool = False
    whatsapp_bot_enabled: bool = False
    deepseek_api_key: str = ""
    deepseek_api_key_configured: bool = False
    whatsapp_bot_ready: bool = False
    product_mcp_url: str = ""
    product_mcp_token: str = ""
    google_shopping_enabled: bool = False
    google_shopping_country: str = "CL"
    google_shopping_language: str = "es"
    google_shopping_currency: str = "CLP"
    google_shopping_brand: str = ""
    google_shopping_feed_url: str = ""
    facebook_catalog_enabled: bool = False
    facebook_page_id: str = ""
    instagram_shopping_enabled: bool = False
    meta_catalog_feed_url: str = ""
    facebook_messenger_enabled: bool = False
    instagram_messaging_enabled: bool = False
    facebook_page_access_token_configured: bool = False
    instagram_account_id: str = ""
    facebook_bot_enabled: bool = False
    instagram_bot_enabled: bool = False
    facebook_inbox_ready: bool = False
    instagram_inbox_ready: bool = False
    facebook_posts_ready: bool = False
    instagram_posts_ready: bool = False
    facebook_bot_ready: bool = False
    instagram_bot_ready: bool = False
    social_webhook_url: str = ""
    schedule: str
    support_label: str
    support_href: str
    contact_email: str
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password_configured: bool = False
    smtp_from: str = ""
    smtp_use_tls: bool = True
    smtp_ready: bool = False
    store_url: str
    store_logo_url: str
    store_favicon_url: str = ""
    seo_title: str = ""
    seo_description: str = ""
    seo_keywords: str = ""
    storefront_template: str
    multilingual_enabled: bool
    default_locale: str
    account_label: str
    account_href: str
    promo_messages: list[str]
    returns_enabled: bool = False
    returns_days: int = 30
    header_links: list[HeaderNavLink]
    footer_links: list[FooterNavLink] = []
    social_links: list[SocialLink]
    theme_colors: dict[str, str]
    payment_gateway_enabled: bool = False
    payment_gateway_provider: str = ""
    payment_gateway_merchant_id: str = ""
    payment_gateway_environment: str = "sandbox"
    payment_gateway_api_key_configured: bool = False
    payment_country: str = "CL"
    currency_id: str | None = None
    currency_code: str = "CLP"
    currency_symbol: str = "$"
    currency_locale: str = "es-CL"
    currency_decimals: int = 0
    payment_methods: dict = Field(default_factory=dict)
    shipping_amount: int = 4990
    promo_popup_enabled: bool = True
    promo_popup_duration_seconds: int = 6
    promo_popup_interval_min_seconds: int = 10
    promo_popup_interval_max_seconds: int = 30
    promo_popup_position: str = "bottom-left"
    promo_popup_messages: list[str] = Field(default_factory=lambda: list(DEFAULT_PROMO_POPUP_MESSAGES))
    billing_enabled: bool = False
    billing_country: str = "CL"
    billing_provider: str = ""
    billing_api_key_configured: bool = False
    billing_username: str = ""
    billing_branch: str = "Casa Matriz"
    billing_emitter_rut: str = ""
    billing_emitter_name: str = ""
    billing_emitter_activity: str = ""
    billing_emitter_address: str = ""
    billing_emitter_commune: str = ""
    billing_emitter_city: str = ""
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class StoreSettingsPublicOut(BaseModel):
    phone: str
    phone_href: str
    whatsapp_phone: str = ""
    whatsapp_href: str = ""
    schedule: str
    support_label: str
    support_href: str
    contact_email: str
    store_url: str
    store_logo_url: str
    store_favicon_url: str = ""
    seo_title: str = ""
    seo_description: str = ""
    seo_keywords: str = ""
    storefront_template: str
    multilingual_enabled: bool
    default_locale: str
    account_label: str
    account_href: str
    promo_messages: list[str]
    returns_enabled: bool = False
    returns_days: int = 30
    header_links: list[HeaderNavLink]
    footer_links: list[FooterNavLink] = []
    social_links: list[SocialLink]
    theme_colors: dict[str, str]
    payment_gateway_enabled: bool = False
    payment_gateway_provider: str = ""
    payment_country: str = "CL"
    currency_id: str | None = None
    currency_code: str = "CLP"
    currency_symbol: str = "$"
    currency_locale: str = "es-CL"
    currency_decimals: int = 0
    payment_methods: dict = Field(default_factory=dict)
    shipping_amount: int = 4990
    promo_popup_enabled: bool = True
    promo_popup_duration_seconds: int = 6
    promo_popup_interval_min_seconds: int = 10
    promo_popup_interval_max_seconds: int = 30
    promo_popup_position: str = "bottom-left"
    promo_popup_messages: list[str] = Field(default_factory=lambda: list(DEFAULT_PROMO_POPUP_MESSAGES))
