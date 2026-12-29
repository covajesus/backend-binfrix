from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db.base import Base

settings = get_settings()
database_url = settings.sqlalchemy_database_url
is_sqlite = database_url.startswith("sqlite")

engine_kwargs: dict = {"pool_pre_ping": True}
if is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_recycle"] = 3600

engine = create_engine(database_url, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    from app import models  # noqa: F401
    from app.db.blog_posts_schema import ensure_blog_post_columns
    from app.db.catalog_schema import ensure_catalog_featured_column
    from app.db.image_columns_schema import ensure_image_columns_capacity
    from app.db.customers_schema import ensure_customer_columns
    from app.db.orders_schema import ensure_order_billing_column
    from app.db.payments_schema import ensure_payment_columns
    from app.db.store_settings_schema import ensure_store_settings_columns
    from app.db.whatsapp_schema import ensure_whatsapp_columns
    from app.db.bot_brain_schema import ensure_bot_brain_columns
    from app.db.social_schema import ensure_social_tables
    from app.db.users_schema import ensure_user_columns
    from app.db.product_review_schema import ensure_product_review_columns
    from app.db.promo_popup_schema import ensure_promo_popup_table
    from app.db.license_account_schema import ensure_license_account_schema
    from app.db.currency_seed import ensure_countries_and_currencies
    from app.db.payment_catalog_seed import ensure_payment_catalog

    Base.metadata.create_all(bind=engine)
    ensure_store_settings_columns()
    ensure_whatsapp_columns()
    ensure_bot_brain_columns()
    ensure_social_tables()
    ensure_user_columns()
    ensure_customer_columns()
    ensure_order_billing_column()
    ensure_payment_columns()
    ensure_blog_post_columns()
    ensure_catalog_featured_column()
    ensure_image_columns_capacity()
    ensure_product_review_columns()
    ensure_promo_popup_table()
    ensure_license_account_schema()
    ensure_countries_and_currencies()
    ensure_payment_catalog()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
