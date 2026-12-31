import re

from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ConflictError
from app.db.store_settings_seed_data import DEMO_STORE_SETTINGS
from app.models.store_settings import StoreSettings
from app.models.tenant import Tenant
from app.repositories.base import BaseRepository
from app.services.google_shopping_feed_service import (
    FEED_GOOGLE,
    FEED_META,
    GoogleShoppingFeedService,
)
from app.schemas.store_settings import (
    ALLOWED_BILLING_COUNTRIES,
    ALLOWED_LOCALES,
    ALLOWED_PAYMENT_COUNTRIES,
    ALLOWED_PAYMENT_GATEWAY_ENVIRONMENTS,
    ALLOWED_PROMO_POPUP_POSITIONS,
    ALLOWED_SOCIAL_IDS,
    ALLOWED_STOREFRONT_TEMPLATES,
    DEFAULT_PROMO_POPUP_MESSAGES,
    StoreSettingsOut,
    StoreSettingsPublicOut,
    StoreSettingsUpdate,
)
from app.services.base import BaseService
from app.services.custom_storefront_template_service import CustomStorefrontTemplateService
from app.payments.catalog import admin_payment_methods, merge_payment_methods
from app.utils.store_theme import merge_theme_colors, serialize_theme_colors_update
from app.services.product_catalog_mcp_service import product_mcp_url, whatsapp_bot_ready
from app.services.social_inbox_service import (
    social_bot_ready,
    social_inbox_ready,
    social_webhook_url,
)
from app.services.social_posts_service import social_posts_ready
from app.services.whatsapp_service import whatsapp_cloud_ready, whatsapp_webhook_url


class StoreSettingsRepository(BaseRepository[StoreSettings]):
    model = StoreSettings

    def get_row(self) -> StoreSettings | None:
        if not self.tenant_id:
            return None
        return self._base_query().first()

    def require_row(self, message: str = "Configuración de tienda no encontrada") -> StoreSettings:
        row = self.get_row()
        if row is None:
            raise AppError(message, 400)
        return row


def _phone_href(phone: str) -> str:
    digits = re.sub(r"[^\d+]", "", phone or "")
    return f"tel:{digits}" if digits else ""


def _whatsapp_digits(phone: str) -> str:
    """International digits only for wa.me links (no leading +)."""
    return re.sub(r"\D", "", phone or "")


def _whatsapp_href(phone: str) -> str:
    digits = _whatsapp_digits(phone)
    if not digits:
        return ""
    return f"https://wa.me/{digits}"


def _whatsapp_token_configured(row: StoreSettings) -> bool:
    return bool((getattr(row, "whatsapp_meta_access_token", None) or "").strip())


def _clamp_int(value, fallback: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = fallback
    return max(minimum, min(maximum, number))


def _promo_popup_position(value) -> str:
    position = str(value or "").strip().lower()
    if position in ALLOWED_PROMO_POPUP_POSITIONS:
        return position
    return "bottom-left"


def _promo_popup_messages(value) -> list[str]:
    """Return configured promotional lines, or the default catalog messages."""
    rows = value if isinstance(value, list) else []
    messages = [str(item).strip() for item in rows if str(item).strip()]
    return messages or list(DEFAULT_PROMO_POPUP_MESSAGES)


def _whatsapp_catalog_ready(row: StoreSettings) -> bool:
    """True when Meta catalog credentials are complete enough to sync later."""
    return bool(
        getattr(row, "whatsapp_catalog_enabled", False)
        and (getattr(row, "whatsapp_waba_id", None) or "").strip()
        and (getattr(row, "whatsapp_phone_number_id", None) or "").strip()
        and (getattr(row, "whatsapp_catalog_id", None) or "").strip()
        and _whatsapp_token_configured(row)
    )


def _link_value(link, key: str, default: str | bool = "") -> str | bool:
    if isinstance(link, dict):
        return link.get(key, default)
    return getattr(link, key, default)


def _serialize_social_links(links: list) -> list[dict]:
    result: list[dict] = []
    for link in links:
        network_id = str(_link_value(link, "id")).strip().lower()
        if network_id not in ALLOWED_SOCIAL_IDS:
            raise ConflictError(f"Red social no válida: {network_id}")
        href = str(_link_value(link, "href")).strip()
        if not href:
            continue
        result.append(
            {
                "id": network_id,
                "label": str(_link_value(link, "label")).strip(),
                "href": href,
                "show_in_header": bool(_link_value(link, "show_in_header", False)),
                "show_in_footer": bool(_link_value(link, "show_in_footer", False)),
            }
        )
    return result


def _serialize_header_links(links: list) -> list[dict]:
    result: list[dict] = []
    for link in links:
        label = str(_link_value(link, "label")).strip()
        href = str(_link_value(link, "href")).strip()
        if not label or not href:
            continue
        group = str(_link_value(link, "group", "left")).strip().lower()
        if group not in {"left", "right"}:
            group = "left"
        result.append({"label": label, "href": href, "group": group})
    return result


def _serialize_footer_links(links: list) -> list[dict]:
    result: list[dict] = []
    for link in links:
        label = str(_link_value(link, "label")).strip()
        href = str(_link_value(link, "href")).strip()
        if not label or not href:
            continue
        column = str(_link_value(link, "column", "shop")).strip().lower()
        if column not in {"shop", "info"}:
            column = "shop"
        result.append({"label": label, "href": href, "column": column})
    return result


_RETURNS_PHRASE = "cambios y devoluciones"


def _without_returns_phrase(messages: list) -> list[str]:
    return [
        message
        for message in messages
        if _RETURNS_PHRASE not in str(message).lower()
    ]


def _serialize_promo_messages(messages: list) -> list[str]:
    result: list[str] = []
    for message in messages:
        text = str(message).strip()
        if text and _RETURNS_PHRASE not in text.lower():
            result.append(text)
    return result


def _payment_methods_for_row(row: StoreSettings) -> dict:
    methods = admin_payment_methods(merge_payment_methods(row.payment_methods))
    stored = row.payment_methods if isinstance(row.payment_methods, dict) else {}
    stored_webpay = (stored.get("CL") or {}).get("webpay") if isinstance(stored.get("CL"), dict) else {}
    if not isinstance(stored_webpay, dict) or "environment" not in stored_webpay:
        methods["CL"]["webpay"]["environment"] = row.payment_gateway_environment or "sandbox"
    return methods


def _active_template(template_id: str | None) -> str:
    value = (template_id or "lamora").strip().lower()
    if value in ALLOWED_STOREFRONT_TEMPLATES or value.startswith("custom-"):
        return value
    return "lamora"


def _resolve_currency(db: Session | None, row: StoreSettings) -> tuple[str | None, str, str, str, int]:
    """Resolve currency_id, code, symbol, locale, decimals from currencies table."""
    if db is not None:
        from app.services.currency_service import CurrencyRepository

        repo = CurrencyRepository(db)
        cur = repo.get_by_id(row.currency_id) if getattr(row, "currency_id", None) else None
        if cur is None and getattr(row, "google_shopping_currency", None):
            cur = repo.get_by_code(row.google_shopping_currency)
        if cur is not None:
            return cur.id, cur.code, cur.symbol, cur.locale, cur.decimals
    fallback_code = (getattr(row, "google_shopping_currency", None) or "CLP").strip().upper() or "CLP"
    fallback_locale = "es-HN" if fallback_code == "HNL" else "es-CL"
    fallback_symbol = "L" if fallback_code == "HNL" else ("$" if fallback_code == "CLP" else fallback_code)
    return getattr(row, "currency_id", None), fallback_code, fallback_symbol, fallback_locale, 0


def _to_out(row: StoreSettings, db: Session | None = None) -> StoreSettingsOut:
    defaults = DEMO_STORE_SETTINGS
    template_id = _active_template(row.storefront_template)
    whatsapp = getattr(row, "whatsapp_phone", None) or ""
    token_ok = _whatsapp_token_configured(row)
    cur_id, cur_code, cur_symbol, cur_locale, cur_decimals = _resolve_currency(db, row)
    return StoreSettingsOut(
        phone=row.phone or "",
        phone_href=_phone_href(row.phone),
        whatsapp_phone=whatsapp,
        whatsapp_href=_whatsapp_href(whatsapp),
        whatsapp_catalog_enabled=bool(getattr(row, "whatsapp_catalog_enabled", False)),
        whatsapp_waba_id=(getattr(row, "whatsapp_waba_id", None) or "").strip(),
        whatsapp_phone_number_id=(getattr(row, "whatsapp_phone_number_id", None) or "").strip(),
        whatsapp_catalog_id=(getattr(row, "whatsapp_catalog_id", None) or "").strip(),
        whatsapp_meta_access_token_configured=token_ok,
        whatsapp_catalog_ready=_whatsapp_catalog_ready(row),
        whatsapp_cloud_enabled=bool(getattr(row, "whatsapp_cloud_enabled", False)),
        whatsapp_app_id=(getattr(row, "whatsapp_app_id", None) or "").strip(),
        whatsapp_app_secret_configured=bool(
            (getattr(row, "whatsapp_app_secret", None) or "").strip()
        ),
        whatsapp_verify_token=(getattr(row, "whatsapp_verify_token", None) or "").strip(),
        whatsapp_webhook_url=whatsapp_webhook_url(row.tenant_id) if row.tenant_id else "",
        whatsapp_inbox_ready=whatsapp_cloud_ready(row),
        whatsapp_bot_enabled=bool(getattr(row, "whatsapp_bot_enabled", False)),
        deepseek_api_key=(getattr(row, "deepseek_api_key", None) or "").strip(),
        deepseek_api_key_configured=bool((getattr(row, "deepseek_api_key", None) or "").strip()),
        whatsapp_bot_ready=whatsapp_bot_ready(row),
        product_mcp_url=product_mcp_url(),
        product_mcp_token=(getattr(row, "product_mcp_token", None) or "").strip(),
        google_shopping_enabled=bool(getattr(row, "google_shopping_enabled", False)),
        google_shopping_country=(getattr(row, "google_shopping_country", None) or "CL").strip().upper()
        or "CL",
        google_shopping_language=(getattr(row, "google_shopping_language", None) or "es").strip().lower()
        or "es",
        google_shopping_currency=(getattr(row, "google_shopping_currency", None) or "CLP").strip().upper()
        or "CLP",
        google_shopping_brand=(getattr(row, "google_shopping_brand", None) or "").strip(),
        google_shopping_feed_url="",
        facebook_catalog_enabled=bool(getattr(row, "facebook_catalog_enabled", False)),
        facebook_page_id=(getattr(row, "facebook_page_id", None) or "").strip(),
        instagram_shopping_enabled=bool(getattr(row, "instagram_shopping_enabled", False)),
        meta_catalog_feed_url="",
        facebook_messenger_enabled=bool(getattr(row, "facebook_messenger_enabled", False)),
        instagram_messaging_enabled=bool(getattr(row, "instagram_messaging_enabled", False)),
        facebook_page_access_token_configured=bool(
            (getattr(row, "facebook_page_access_token", None) or "").strip()
        ),
        instagram_account_id=(getattr(row, "instagram_account_id", None) or "").strip(),
        facebook_bot_enabled=bool(getattr(row, "facebook_bot_enabled", False)),
        instagram_bot_enabled=bool(getattr(row, "instagram_bot_enabled", False)),
        facebook_inbox_ready=social_inbox_ready(row, "facebook"),
        instagram_inbox_ready=social_inbox_ready(row, "instagram"),
        facebook_posts_ready=social_posts_ready(row, "facebook"),
        instagram_posts_ready=social_posts_ready(row, "instagram"),
        facebook_bot_ready=social_bot_ready(row, "facebook"),
        instagram_bot_ready=social_bot_ready(row, "instagram"),
        social_webhook_url=social_webhook_url(row.tenant_id) if row.tenant_id else "",
        schedule=row.schedule or "",
        support_label=row.support_label or "",
        support_href=row.support_href or "/help",
        contact_email=row.contact_email or "",
        smtp_host=(getattr(row, "smtp_host", None) or "").strip(),
        smtp_port=int(getattr(row, "smtp_port", 587) or 587),
        smtp_user=(getattr(row, "smtp_user", None) or "").strip(),
        smtp_password_configured=bool((getattr(row, "smtp_password", None) or "").strip()),
        smtp_from=(getattr(row, "smtp_from", None) or "").strip(),
        smtp_use_tls=bool(getattr(row, "smtp_use_tls", True)),
        smtp_ready=bool(
            (getattr(row, "smtp_host", None) or "").strip()
            and (getattr(row, "smtp_password", None) or "").strip()
            and (
                (getattr(row, "smtp_from", None) or "").strip()
                or (getattr(row, "smtp_user", None) or "").strip()
            )
        ),
        store_url=row.store_url or "",
        store_logo_url=row.store_logo_url or "",
        store_favicon_url=(getattr(row, "store_favicon_url", None) or "").strip(),
        seo_title=str(getattr(row, "seo_title", None) or "").strip(),
        seo_description=str(getattr(row, "seo_description", None) or "").strip(),
        seo_keywords=str(getattr(row, "seo_keywords", None) or "").strip(),
        storefront_template=template_id,
        multilingual_enabled=bool(row.multilingual_enabled),
        default_locale=row.default_locale or "es",
        account_label=row.account_label or defaults.get("account_label", ""),
        account_href=row.account_href or defaults.get("account_href", "/help"),
        promo_messages=_without_returns_phrase(
            row.promo_messages or list(defaults.get("promo_messages", []))
        ),
        returns_enabled=bool(row.returns_enabled),
        returns_days=row.returns_days or 30,
        header_links=row.header_links or list(defaults.get("header_links", [])),
        footer_links=getattr(row, "footer_links", None) or [],
        social_links=row.social_links or [],
        theme_colors=merge_theme_colors(template_id, row.theme_colors or {}),
        payment_gateway_enabled=bool(row.payment_gateway_enabled),
        payment_gateway_provider=row.payment_gateway_provider or "",
        payment_gateway_merchant_id=row.payment_gateway_merchant_id or "",
        payment_gateway_environment=row.payment_gateway_environment or "sandbox",
        payment_gateway_api_key_configured=bool((row.payment_gateway_api_key or "").strip()),
        payment_country=row.payment_country or "CL",
        currency_id=cur_id,
        currency_code=cur_code,
        currency_symbol=cur_symbol,
        currency_locale=cur_locale,
        currency_decimals=cur_decimals,
        payment_methods=_payment_methods_for_row(row),
        shipping_amount=max(0, int(getattr(row, "shipping_amount", 0) or 0)),
        promo_popup_enabled=bool(getattr(row, "promo_popup_enabled", True)),
        promo_popup_duration_seconds=_clamp_int(
            getattr(row, "promo_popup_duration_seconds", 6), 6, 3, 20
        ),
        promo_popup_interval_min_seconds=_clamp_int(
            getattr(row, "promo_popup_interval_min_seconds", 10), 10, 10, 120
        ),
        promo_popup_interval_max_seconds=max(
            _clamp_int(getattr(row, "promo_popup_interval_min_seconds", 10), 10, 10, 120),
            _clamp_int(getattr(row, "promo_popup_interval_max_seconds", 30), 30, 10, 180),
        ),
        promo_popup_position=_promo_popup_position(getattr(row, "promo_popup_position", None)),
        promo_popup_messages=_promo_popup_messages(getattr(row, "promo_popup_messages", None)),
        billing_enabled=bool(row.billing_enabled),
        billing_country=row.billing_country or "CL",
        billing_provider=row.billing_provider or "",
        billing_api_key_configured=bool((row.billing_api_key or "").strip()),
        billing_username=row.billing_username or "",
        billing_branch=row.billing_branch or "Casa Matriz",
        billing_emitter_rut=row.billing_emitter_rut or "",
        billing_emitter_name=row.billing_emitter_name or "",
        billing_emitter_activity=row.billing_emitter_activity or "",
        billing_emitter_address=row.billing_emitter_address or "",
        billing_emitter_commune=row.billing_emitter_commune or "",
        billing_emitter_city=row.billing_emitter_city or "",
        updated_at=row.updated_at,
    )


def _to_public_out(row: StoreSettings, db: Session | None = None) -> StoreSettingsPublicOut:
    admin = _to_out(row, db=db)
    return StoreSettingsPublicOut(
        phone=admin.phone,
        phone_href=admin.phone_href,
        whatsapp_phone=admin.whatsapp_phone,
        whatsapp_href=admin.whatsapp_href,
        schedule=admin.schedule,
        support_label=admin.support_label,
        support_href=admin.support_href,
        contact_email=admin.contact_email,
        store_url=admin.store_url,
        store_logo_url=admin.store_logo_url,
        store_favicon_url=admin.store_favicon_url,
        seo_title=admin.seo_title,
        seo_description=admin.seo_description,
        seo_keywords=admin.seo_keywords,
        storefront_template=admin.storefront_template,
        multilingual_enabled=admin.multilingual_enabled,
        default_locale=admin.default_locale,
        account_label=admin.account_label,
        account_href=admin.account_href,
        promo_messages=admin.promo_messages,
        returns_enabled=admin.returns_enabled,
        returns_days=admin.returns_days,
        header_links=admin.header_links,
        footer_links=admin.footer_links,
        social_links=admin.social_links,
        theme_colors=admin.theme_colors,
        payment_gateway_enabled=admin.payment_gateway_enabled,
        payment_gateway_provider=admin.payment_gateway_provider,
        payment_country=admin.payment_country,
        currency_id=admin.currency_id,
        currency_code=admin.currency_code,
        currency_symbol=admin.currency_symbol,
        currency_locale=admin.currency_locale,
        currency_decimals=admin.currency_decimals,
        payment_methods=admin.payment_methods,
        shipping_amount=admin.shipping_amount,
        promo_popup_enabled=admin.promo_popup_enabled,
        promo_popup_duration_seconds=admin.promo_popup_duration_seconds,
        promo_popup_interval_min_seconds=admin.promo_popup_interval_min_seconds,
        promo_popup_interval_max_seconds=admin.promo_popup_interval_max_seconds,
        promo_popup_position=admin.promo_popup_position,
        promo_popup_messages=admin.promo_popup_messages,
    )


class StoreSettingsService(BaseService):
    def __init__(self, db: Session, tenant_id: str | None = None):
        super().__init__(db)
        self.tenant_id = tenant_id

    def _defaults(self) -> dict:
        return {
            "phone": DEMO_STORE_SETTINGS["phone"],
            "whatsapp_phone": DEMO_STORE_SETTINGS.get("whatsapp_phone", ""),
            "whatsapp_catalog_enabled": bool(
                DEMO_STORE_SETTINGS.get("whatsapp_catalog_enabled", False)
            ),
            "whatsapp_waba_id": DEMO_STORE_SETTINGS.get("whatsapp_waba_id", ""),
            "whatsapp_phone_number_id": DEMO_STORE_SETTINGS.get(
                "whatsapp_phone_number_id", ""
            ),
            "whatsapp_catalog_id": DEMO_STORE_SETTINGS.get("whatsapp_catalog_id", ""),
            "whatsapp_meta_access_token": DEMO_STORE_SETTINGS.get(
                "whatsapp_meta_access_token", ""
            ),
            "whatsapp_cloud_enabled": bool(
                DEMO_STORE_SETTINGS.get("whatsapp_cloud_enabled", False)
            ),
            "whatsapp_app_id": DEMO_STORE_SETTINGS.get("whatsapp_app_id", ""),
            "whatsapp_app_secret": DEMO_STORE_SETTINGS.get("whatsapp_app_secret", ""),
            "whatsapp_verify_token": DEMO_STORE_SETTINGS.get("whatsapp_verify_token", ""),
            "whatsapp_bot_enabled": bool(DEMO_STORE_SETTINGS.get("whatsapp_bot_enabled", False)),
            "deepseek_api_key": DEMO_STORE_SETTINGS.get("deepseek_api_key", ""),
            "product_mcp_token": DEMO_STORE_SETTINGS.get("product_mcp_token", ""),
            "google_shopping_enabled": bool(
                DEMO_STORE_SETTINGS.get("google_shopping_enabled", False)
            ),
            "google_shopping_country": DEMO_STORE_SETTINGS.get(
                "google_shopping_country", "CL"
            ),
            "google_shopping_language": DEMO_STORE_SETTINGS.get(
                "google_shopping_language", "es"
            ),
            "google_shopping_currency": DEMO_STORE_SETTINGS.get(
                "google_shopping_currency", "CLP"
            ),
            "google_shopping_brand": DEMO_STORE_SETTINGS.get("google_shopping_brand", ""),
            "facebook_catalog_enabled": bool(
                DEMO_STORE_SETTINGS.get("facebook_catalog_enabled", False)
            ),
            "facebook_page_id": DEMO_STORE_SETTINGS.get("facebook_page_id", ""),
            "instagram_shopping_enabled": bool(
                DEMO_STORE_SETTINGS.get("instagram_shopping_enabled", False)
            ),
            "schedule": DEMO_STORE_SETTINGS["schedule"],
            "support_label": DEMO_STORE_SETTINGS["support_label"],
            "support_href": DEMO_STORE_SETTINGS["support_href"],
            "contact_email": DEMO_STORE_SETTINGS["contact_email"],
            "store_url": DEMO_STORE_SETTINGS["store_url"],
            "store_logo_url": DEMO_STORE_SETTINGS.get(
                "store_logo_url", "https://binfrix.io/logo.png"
            ),
            "store_favicon_url": DEMO_STORE_SETTINGS.get("store_favicon_url", ""),
            "seo_title": DEMO_STORE_SETTINGS.get("seo_title", ""),
            "seo_description": DEMO_STORE_SETTINGS.get("seo_description", ""),
            "seo_keywords": DEMO_STORE_SETTINGS.get("seo_keywords", ""),
            "storefront_template": DEMO_STORE_SETTINGS.get("storefront_template", "sports"),
            "multilingual_enabled": DEMO_STORE_SETTINGS.get("multilingual_enabled", False),
            "default_locale": DEMO_STORE_SETTINGS.get("default_locale", "es"),
            "account_label": DEMO_STORE_SETTINGS.get("account_label", ""),
            "account_href": DEMO_STORE_SETTINGS.get("account_href", "/help"),
            "promo_messages": list(DEMO_STORE_SETTINGS.get("promo_messages", [])),
            "returns_enabled": False,
            "returns_days": 30,
            "header_links": list(DEMO_STORE_SETTINGS.get("header_links", [])),
            "footer_links": [],
            "social_links": list(DEMO_STORE_SETTINGS["social_links"]),
            "theme_colors": {},
        }

    def _get_row(self, tenant_id: str) -> StoreSettings | None:
        return StoreSettingsRepository(self.db, tenant_id=tenant_id).get_row()

    def _with_feed_url(self, tenant_id: str, out: StoreSettingsOut) -> StoreSettingsOut:
        tenant = self.db.get(Tenant, tenant_id)
        if tenant is None or not tenant.slug:
            return out
        feeds = GoogleShoppingFeedService(self.db)
        return out.model_copy(
            update={
                "google_shopping_feed_url": feeds.feed_url_for_slug(tenant.slug, FEED_GOOGLE),
                "meta_catalog_feed_url": feeds.feed_url_for_slug(tenant.slug, FEED_META),
            }
        )

    def get_or_create(self, tenant_id: str) -> StoreSettingsOut:
        row = self._get_row(tenant_id)
        if row is None:
            defaults = self._defaults()
            row = StoreSettings(tenant_id=tenant_id, **defaults)
            self.db.add(row)
            self.commit()
            row = self._get_row(tenant_id)
        self._ensure_product_mcp_token(row)
        return self._with_feed_url(tenant_id, _to_out(row, db=self.db))

    def get_or_create_public(self, tenant_id: str) -> StoreSettingsPublicOut:
        row = self._get_row(tenant_id)
        if row is None:
            defaults = self._defaults()
            row = StoreSettings(tenant_id=tenant_id, **defaults)
            self.db.add(row)
            self.commit()
            row = self._get_row(tenant_id)
        return _to_public_out(row, db=self.db)

    def get_settings(self) -> StoreSettingsOut:
        if not self.tenant_id:
            raise ConflictError("Tenant no definido")
        return self.get_or_create(self.tenant_id)

    def update_settings_store_url(self, store_url: str) -> None:
        """Set the public store URL without committing; caller owns the transaction."""
        if not self.tenant_id:
            raise ConflictError("Tenant no definido")
        row = self._get_row(self.tenant_id)
        if row is None:
            defaults = self._defaults()
            row = StoreSettings(tenant_id=self.tenant_id, **defaults)
            self.db.add(row)
        row.store_url = store_url.strip()

    def update_settings(self, payload: StoreSettingsUpdate) -> StoreSettingsOut:
        if not self.tenant_id:
            raise ConflictError("Tenant no definido")

        row = self._get_row(self.tenant_id)
        if row is None:
            defaults = self._defaults()
            row = StoreSettings(tenant_id=self.tenant_id, **defaults)
            self.db.add(row)

        data = payload.model_dump(exclude_unset=True)
        if "phone" in data and data["phone"] is not None:
            data["phone"] = data["phone"].strip()
        if "whatsapp_phone" in data and data["whatsapp_phone"] is not None:
            data["whatsapp_phone"] = data["whatsapp_phone"].strip()
        if "whatsapp_catalog_enabled" in data and data["whatsapp_catalog_enabled"] is not None:
            data["whatsapp_catalog_enabled"] = bool(data["whatsapp_catalog_enabled"])
        for wa_field in (
            "whatsapp_waba_id",
            "whatsapp_phone_number_id",
            "whatsapp_catalog_id",
        ):
            if wa_field in data and data[wa_field] is not None:
                data[wa_field] = str(data[wa_field]).strip()
        if "whatsapp_meta_access_token" in data:
            token = (data.pop("whatsapp_meta_access_token") or "").strip()
            if token:
                row.whatsapp_meta_access_token = token
        if "whatsapp_cloud_enabled" in data and data["whatsapp_cloud_enabled"] is not None:
            data["whatsapp_cloud_enabled"] = bool(data["whatsapp_cloud_enabled"])
        if "whatsapp_app_id" in data and data["whatsapp_app_id"] is not None:
            data["whatsapp_app_id"] = str(data["whatsapp_app_id"]).strip()
        if "whatsapp_app_secret" in data:
            secret = (data.pop("whatsapp_app_secret") or "").strip()
            if secret:
                row.whatsapp_app_secret = secret
        if "whatsapp_verify_token" in data and data["whatsapp_verify_token"] is not None:
            data["whatsapp_verify_token"] = str(data["whatsapp_verify_token"]).strip()
        if "whatsapp_bot_enabled" in data and data["whatsapp_bot_enabled"] is not None:
            data["whatsapp_bot_enabled"] = bool(data["whatsapp_bot_enabled"])
        if "deepseek_api_key" in data:
            deepseek_key = (data.pop("deepseek_api_key") or "").strip()
            if deepseek_key:
                row.deepseek_api_key = deepseek_key
        if "google_shopping_enabled" in data and data["google_shopping_enabled"] is not None:
            data["google_shopping_enabled"] = bool(data["google_shopping_enabled"])
        if "google_shopping_country" in data and data["google_shopping_country"] is not None:
            data["google_shopping_country"] = data["google_shopping_country"].strip().upper() or "CL"
        if "google_shopping_language" in data and data["google_shopping_language"] is not None:
            data["google_shopping_language"] = data["google_shopping_language"].strip().lower() or "es"
        if "google_shopping_currency" in data and data["google_shopping_currency"] is not None:
            data["google_shopping_currency"] = data["google_shopping_currency"].strip().upper() or "CLP"
        if "google_shopping_brand" in data and data["google_shopping_brand"] is not None:
            data["google_shopping_brand"] = data["google_shopping_brand"].strip()
        if "facebook_catalog_enabled" in data and data["facebook_catalog_enabled"] is not None:
            data["facebook_catalog_enabled"] = bool(data["facebook_catalog_enabled"])
        if "facebook_page_id" in data and data["facebook_page_id"] is not None:
            data["facebook_page_id"] = str(data["facebook_page_id"]).strip()
        if "instagram_shopping_enabled" in data and data["instagram_shopping_enabled"] is not None:
            data["instagram_shopping_enabled"] = bool(data["instagram_shopping_enabled"])
        if "facebook_messenger_enabled" in data and data["facebook_messenger_enabled"] is not None:
            data["facebook_messenger_enabled"] = bool(data["facebook_messenger_enabled"])
        if "instagram_messaging_enabled" in data and data["instagram_messaging_enabled"] is not None:
            data["instagram_messaging_enabled"] = bool(data["instagram_messaging_enabled"])
        if "facebook_page_access_token" in data:
            page_token = (data.pop("facebook_page_access_token") or "").strip()
            if page_token:
                row.facebook_page_access_token = page_token
        if "instagram_account_id" in data and data["instagram_account_id"] is not None:
            data["instagram_account_id"] = str(data["instagram_account_id"]).strip()
        if "facebook_bot_enabled" in data and data["facebook_bot_enabled"] is not None:
            data["facebook_bot_enabled"] = bool(data["facebook_bot_enabled"])
        if "instagram_bot_enabled" in data and data["instagram_bot_enabled"] is not None:
            data["instagram_bot_enabled"] = bool(data["instagram_bot_enabled"])
        if "schedule" in data and data["schedule"] is not None:
            data["schedule"] = data["schedule"].strip()
        if "support_label" in data and data["support_label"] is not None:
            data["support_label"] = data["support_label"].strip()
        if "support_href" in data and data["support_href"] is not None:
            data["support_href"] = data["support_href"].strip() or "/help"
        if "contact_email" in data and data["contact_email"] is not None:
            data["contact_email"] = data["contact_email"].strip()
        if "store_url" in data and data["store_url"] is not None:
            data["store_url"] = data["store_url"].strip()
        if "store_logo_url" in data and data["store_logo_url"] is not None:
            data["store_logo_url"] = data["store_logo_url"].strip()
        if "store_favicon_url" in data and data["store_favicon_url"] is not None:
            data["store_favicon_url"] = data["store_favicon_url"].strip()
        for seo_field in ("seo_title", "seo_description", "seo_keywords"):
            if seo_field in data and data[seo_field] is not None:
                data[seo_field] = str(data[seo_field]).strip()
        if "storefront_template" in data and data["storefront_template"] is not None:
            template_id = data["storefront_template"].strip().lower()
            if not CustomStorefrontTemplateService.is_allowed_template_id(
                self.db,
                self.tenant_id,
                template_id,
            ):
                raise ConflictError(f"Plantilla no válida: {template_id}")
            data["storefront_template"] = template_id
        if "default_locale" in data and data["default_locale"] is not None:
            locale = data["default_locale"].strip().lower()
            if locale not in ALLOWED_LOCALES:
                raise ConflictError(f"Idioma no válido: {locale}")
            data["default_locale"] = locale
        if "multilingual_enabled" in data and data["multilingual_enabled"] is not None:
            data["multilingual_enabled"] = bool(data["multilingual_enabled"])
        if "account_label" in data and data["account_label"] is not None:
            data["account_label"] = data["account_label"].strip()
        if "account_href" in data and data["account_href"] is not None:
            data["account_href"] = data["account_href"].strip() or "/help"
        if "promo_messages" in data and data["promo_messages"] is not None:
            data["promo_messages"] = _serialize_promo_messages(data["promo_messages"])
        if "returns_enabled" in data and data["returns_enabled"] is not None:
            data["returns_enabled"] = bool(data["returns_enabled"])
        if "returns_days" in data and data["returns_days"] is not None:
            data["returns_days"] = max(1, min(365, int(data["returns_days"])))
        if "header_links" in data and data["header_links"] is not None:
            data["header_links"] = _serialize_header_links(data["header_links"])
        if "footer_links" in data and data["footer_links"] is not None:
            data["footer_links"] = _serialize_footer_links(data["footer_links"])
        if "social_links" in data and data["social_links"] is not None:
            data["social_links"] = _serialize_social_links(data["social_links"])
        if "theme_colors" in data and data["theme_colors"] is not None:
            serialized = serialize_theme_colors_update(data["theme_colors"])
            existing = merge_theme_colors(
                _active_template(row.storefront_template),
                row.theme_colors or {},
            )
            existing.update(serialized)
            data["theme_colors"] = existing
        if "payment_gateway_provider" in data and data["payment_gateway_provider"] is not None:
            data["payment_gateway_provider"] = data["payment_gateway_provider"].strip().lower()
        if "payment_gateway_merchant_id" in data and data["payment_gateway_merchant_id"] is not None:
            data["payment_gateway_merchant_id"] = data["payment_gateway_merchant_id"].strip()
        if "payment_gateway_environment" in data and data["payment_gateway_environment"] is not None:
            env = data["payment_gateway_environment"].strip().lower()
            if env not in ALLOWED_PAYMENT_GATEWAY_ENVIRONMENTS:
                raise ConflictError(f"Ambiente de pasarela no válido: {env}")
            data["payment_gateway_environment"] = env
        if "payment_gateway_enabled" in data and data["payment_gateway_enabled"] is not None:
            data["payment_gateway_enabled"] = bool(data["payment_gateway_enabled"])
        if "currency_id" in data:
            cid = (data["currency_id"] or "").strip() or None
            data["currency_id"] = cid
            if cid:
                from app.services.currency_service import CurrencyRepository

                cur = CurrencyRepository(self.db).get_by_id(cid)
                if cur is not None:
                    data["google_shopping_currency"] = cur.code
        if "payment_country" in data and data["payment_country"] is not None:
            country = data["payment_country"].strip().upper()
            if country not in ALLOWED_PAYMENT_COUNTRIES:
                raise ConflictError(f"País de pagos no válido: {country}")
            data["payment_country"] = country
        if "shipping_amount" in data and data["shipping_amount"] is not None:
            data["shipping_amount"] = max(0, int(data["shipping_amount"]))
        if "promo_popup_enabled" in data and data["promo_popup_enabled"] is not None:
            data["promo_popup_enabled"] = bool(data["promo_popup_enabled"])
        if "promo_popup_duration_seconds" in data and data["promo_popup_duration_seconds"] is not None:
            data["promo_popup_duration_seconds"] = _clamp_int(
                data["promo_popup_duration_seconds"], 6, 3, 20
            )
        if "promo_popup_interval_min_seconds" in data and data["promo_popup_interval_min_seconds"] is not None:
            data["promo_popup_interval_min_seconds"] = _clamp_int(
                data["promo_popup_interval_min_seconds"], 10, 10, 120
            )
        if "promo_popup_interval_max_seconds" in data and data["promo_popup_interval_max_seconds"] is not None:
            data["promo_popup_interval_max_seconds"] = _clamp_int(
                data["promo_popup_interval_max_seconds"], 30, 10, 180
            )
        if (
            "promo_popup_interval_min_seconds" in data
            and "promo_popup_interval_max_seconds" in data
            and data["promo_popup_interval_min_seconds"] > data["promo_popup_interval_max_seconds"]
        ):
            data["promo_popup_interval_max_seconds"] = data["promo_popup_interval_min_seconds"]
        if "promo_popup_position" in data and data["promo_popup_position"] is not None:
            data["promo_popup_position"] = _promo_popup_position(data["promo_popup_position"])
        if "promo_popup_messages" in data and data["promo_popup_messages"] is not None:
            data["promo_popup_messages"] = _promo_popup_messages(data["promo_popup_messages"])
        if "payment_methods" in data and data["payment_methods"] is not None:
            merged = merge_payment_methods(data["payment_methods"], row.payment_methods)
            data["payment_methods"] = merged
            webpay = merged.get("CL", {}).get("webpay", {})
            data["payment_gateway_enabled"] = bool(webpay.get("enabled"))
            data["payment_gateway_environment"] = webpay.get("environment") or "sandbox"
            if webpay.get("enabled") and not (row.payment_gateway_provider or "").strip():
                data["payment_gateway_provider"] = "transbank_cl"
        if "payment_gateway_api_key" in data:
            api_key = (data.pop("payment_gateway_api_key") or "").strip()
            if api_key:
                row.payment_gateway_api_key = api_key
        if "billing_country" in data and data["billing_country"] is not None:
            country = data["billing_country"].strip().upper()
            if country not in ALLOWED_BILLING_COUNTRIES:
                raise ConflictError(f"País de facturación no válido: {country}")
            data["billing_country"] = country
        if "billing_provider" in data and data["billing_provider"] is not None:
            data["billing_provider"] = data["billing_provider"].strip().lower()
        if "billing_enabled" in data and data["billing_enabled"] is not None:
            data["billing_enabled"] = bool(data["billing_enabled"])
        if "billing_api_key" in data:
            billing_key = (data.pop("billing_api_key") or "").strip()
            if billing_key:
                row.billing_api_key = billing_key
        if "smtp_password" in data:
            smtp_password = (data.pop("smtp_password") or "").replace(" ", "").strip()
            if smtp_password:
                row.smtp_password = smtp_password
        if "smtp_host" in data and data["smtp_host"] is not None:
            data["smtp_host"] = data["smtp_host"].strip()
        if "smtp_user" in data and data["smtp_user"] is not None:
            data["smtp_user"] = data["smtp_user"].strip()
        if "smtp_from" in data and data["smtp_from"] is not None:
            data["smtp_from"] = data["smtp_from"].strip()
            if not data["smtp_from"]:
                data["smtp_from"] = (data.get("smtp_user") or row.smtp_user or "").strip()
        if "smtp_use_tls" in data and data["smtp_use_tls"] is not None:
            data["smtp_use_tls"] = bool(data["smtp_use_tls"])
        if "billing_username" in data and data["billing_username"] is not None:
            data["billing_username"] = data["billing_username"].strip()
        if "billing_branch" in data and data["billing_branch"] is not None:
            data["billing_branch"] = data["billing_branch"].strip() or "Casa Matriz"
        if "billing_emitter_rut" in data and data["billing_emitter_rut"] is not None:
            data["billing_emitter_rut"] = data["billing_emitter_rut"].strip()
        for field in (
            "billing_emitter_name",
            "billing_emitter_activity",
            "billing_emitter_address",
            "billing_emitter_commune",
            "billing_emitter_city",
        ):
            if field in data and data[field] is not None:
                data[field] = data[field].strip()

        for field, value in data.items():
            setattr(row, field, value)

        if bool(getattr(row, "whatsapp_cloud_enabled", False)) and not (
            getattr(row, "whatsapp_verify_token", None) or ""
        ).strip():
            import secrets

            row.whatsapp_verify_token = secrets.token_urlsafe(24)

        self._ensure_product_mcp_token(row, commit=False)
        self.commit()
        self.db.refresh(row)
        return self._with_feed_url(self.tenant_id, _to_out(row, db=self.db))

    def _ensure_product_mcp_token(self, row: StoreSettings | None, commit: bool = True) -> None:
        """Give this tenant its own MCP token. Tokens are never shared across stores."""
        if row is None:
            return
        if (getattr(row, "product_mcp_token", None) or "").strip():
            return
        import secrets

        row.product_mcp_token = secrets.token_urlsafe(24)
        if commit:
            self.commit()
            self.db.refresh(row)
