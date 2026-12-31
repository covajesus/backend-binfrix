import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import get_settings
from app.core.i18n import resolve_locale, translate_api_message
from app.db.seed import seed_database
from app.db.session import SessionLocal, init_db
from app.routers import (
    auth,
    blog_posts,
    catalog,
    categories,
    contact_messages,
    customers,
    dashboard,
    deepseek_expenses,
    help_pages,
    landing_pages,
    media,
    store_pages,
    license_account,
    licenses,
    orders,
    payments,
    product_reviews,
    promo_popups,
    platform,
    products,
    roles,
    seo_pages,
    sliders,
    store,
    store_custom_domains,
    store_page_layouts,
    store_settings,
    whatsapp,
    social,
    mcp,
    currencies,
    payment_catalog,
    storefront_templates,
    support_tickets,
    tenants,
)
from app.middleware.custom_domain_cors import CustomDomainCORSMiddleware
from app.services.promo_popup_service import PromoPopupService
from app.services.store_cart_service import StoreCartService
from app.services.store_custom_domain_service import StoreCustomDomainService

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    import logging

    logger = logging.getLogger("binfrix")
    logger.info("Iniciando API en puerto %s", settings.app_port)
    logger.info("MySQL %s:%s/%s", settings.mysql_host, settings.mysql_port, settings.mysql_database)
    logger.info("CORS origins (%d): %s", len(settings.cors_origin_list), settings.cors_origin_list)
    if settings.cors_origin_regex.strip():
        logger.info("CORS origin regex: %s", settings.cors_origin_regex)

    try:
        init_db()
        db = SessionLocal()
        try:
            seed_database(db)
        finally:
            db.close()
        logger.info("Base de datos lista")
    except Exception:
        logger.exception("Error al iniciar base de datos")
        raise

    async def _verify_pending_domains() -> None:
        while True:
            await asyncio.sleep(60)
            db = SessionLocal()
            try:
                StoreCustomDomainService(db).verify_pending()
            except Exception:
                logger.exception("Error verificando dominios personalizados")
            finally:
                db.close()

    async def _remind_abandoned_carts() -> None:
        while True:
            await asyncio.sleep(900)
            db = SessionLocal()
            try:
                StoreCartService(db).send_due_reminders()
            except Exception:
                logger.exception("Error enviando recordatorios de carrito")
            finally:
                db.close()

    async def _sync_promo_popups() -> None:
        while True:
            await asyncio.sleep(300)
            db = SessionLocal()
            try:
                PromoPopupService(db).sync_all_tenants()
            except Exception:
                logger.exception("Error sincronizando popups del catálogo")
            finally:
                db.close()

    db = SessionLocal()
    try:
        PromoPopupService(db).sync_all_tenants()
    except Exception:
        logger.exception("Error sincronizando popups del catálogo al iniciar")
    finally:
        db.close()

    watcher = asyncio.create_task(_verify_pending_domains())
    cart_reminders = asyncio.create_task(_remind_abandoned_carts())
    promo_popups = asyncio.create_task(_sync_promo_popups())
    try:
        yield
    finally:
        watcher.cancel()
        cart_reminders.cancel()
        promo_popups.cancel()


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description="API multi-tenant Binfrix para admin y ecommerce.",
    lifespan=lifespan,
)

_cors_regex = settings.cors_origin_regex.strip() or None
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=_cors_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Outer middleware: verified custom domains are not in the static CORS list.
app.add_middleware(CustomDomainCORSMiddleware)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    locale = resolve_locale(request.headers.get("accept-language"))
    detail = exc.detail
    if isinstance(detail, str):
        detail = translate_api_message(detail, locale)
    elif isinstance(detail, list):
        detail = [
            {
                **item,
                "msg": translate_api_message(item.get("msg", ""), locale),
            }
            if isinstance(item, dict)
            else item
            for item in detail
        ]
    return JSONResponse(status_code=exc.status_code, content={"detail": detail})


def _cors_headers_for(request: Request) -> dict[str, str]:
    """Unhandled errors bypass the CORS middleware, so attach the headers here."""
    origin = request.headers.get("origin", "")
    if not origin:
        return {}
    import re

    allowed = origin in settings.cors_origin_list
    pattern = settings.cors_origin_regex.strip()
    if not allowed and pattern and re.fullmatch(pattern, origin):
        allowed = True
    if not allowed:
        from app.services.custom_domain_cache import is_active_custom_origin

        allowed = is_active_custom_origin(origin)
    if not allowed:
        return {}
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Credentials": "true",
        "Vary": "Origin",
    }


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    import logging

    logging.getLogger("binfrix").exception("Unhandled API error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "No se pudo completar la operación. Inténtalo de nuevo."},
        headers=_cors_headers_for(request),
    )


api_prefix = settings.api_prefix
app.include_router(auth.router, prefix=api_prefix)
app.include_router(roles.router, prefix=api_prefix)
app.include_router(tenants.router, prefix=api_prefix)
app.include_router(licenses.router, prefix=api_prefix)
app.include_router(license_account.router, prefix=api_prefix)
app.include_router(products.router, prefix=api_prefix)
app.include_router(categories.router, prefix=api_prefix)
app.include_router(catalog.router, prefix=api_prefix)
app.include_router(customers.router, prefix=api_prefix)
app.include_router(orders.router, prefix=api_prefix)
app.include_router(product_reviews.router, prefix=api_prefix)
app.include_router(promo_popups.router, prefix=api_prefix)
app.include_router(payments.router, prefix=api_prefix)
app.include_router(dashboard.router, prefix=api_prefix)
app.include_router(deepseek_expenses.router, prefix=api_prefix)
app.include_router(platform.router, prefix=api_prefix)
app.include_router(sliders.router, prefix=api_prefix)
app.include_router(help_pages.router, prefix=api_prefix)
app.include_router(landing_pages.router, prefix=api_prefix)
app.include_router(support_tickets.router, prefix=api_prefix)
app.include_router(contact_messages.router, prefix=api_prefix)
app.include_router(blog_posts.router, prefix=api_prefix)
app.include_router(seo_pages.router, prefix=api_prefix)
app.include_router(store_settings.router, prefix=api_prefix)
app.include_router(whatsapp.router, prefix=api_prefix)
app.include_router(social.router, prefix=api_prefix)
app.include_router(mcp.router, prefix=api_prefix)
app.include_router(currencies.router, prefix=api_prefix)
app.include_router(payment_catalog.router, prefix=api_prefix)
app.include_router(store_custom_domains.router, prefix=api_prefix)
app.include_router(store_page_layouts.router, prefix=api_prefix)
app.include_router(store_pages.router, prefix=api_prefix)
app.include_router(media.router, prefix=api_prefix)
app.include_router(storefront_templates.router, prefix=api_prefix)
app.include_router(store.router, prefix=api_prefix)


@app.get("/health")
def health() -> dict[str, str | bool]:
    db_ok = False
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        db_ok = True
    except Exception:
        db_ok = False

    status = "ok" if db_ok else "degraded"
    return {
        "status": status,
        "service": settings.app_name,
        "database": db_ok,
        "api_prefix": settings.api_prefix,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.app_port, reload=True)
