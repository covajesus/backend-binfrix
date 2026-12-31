from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
    )

    app_name: str = "Binfrix API"
    app_port: int = 8097
    api_prefix: str = "/api/v1"
    secret_key: str = "binfrix-dev-secret-change-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174,"
        "http://localhost:5175,http://127.0.0.1:5175,"
        "http://localhost:5176,http://127.0.0.1:5176,"
        "https://binfrix.com,https://www.binfrix.com,"
        "https://admin.binfrix.io,https://binfrix.io,"
        "https://tienda.binfrix.io,https://ecommerce.binfrix.io,"
        "https://binfrix-ecommerce.firebaseapp.com,"
        "https://binfrix-ecommerce.web.app,"
        "https://binfrix-ecommerce-e9d35.firebaseapp.com,"
        "https://binfrix-ecommerce-e9d35.web.app"
    )
    # Allows any https://*.binfrix.io storefront (wildcard subdomains).
    cors_origin_regex: str = r"https://([a-z0-9-]+\.)*binfrix\.io"
    api_public_url: str = "http://localhost:8097"
    ecommerce_public_url: str = "http://localhost:5174"
    # CNAME/A target merchants point custom domains at. Caddy on-demand TLS serves this host.
    storefront_cname_target: str = "stores.binfrix.io"
    # Public IPv4 of the Apache host that terminates HTTPS for merchant custom domains.
    storefront_server_ipv4: str = "160.153.181.32"
    storefront_origin_url: str = "https://binfrix-ecommerce-e9d35.web.app"
    google_client_id: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    # DeepSeek is billed with each tenant's own key. These are shared endpoint defaults only.
    deepseek_api_base: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    # While True, monthly licenses auto-extend one calendar month at a time (free tier).
    license_auto_renew_free: bool = True

    database_url: str = ""

    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3307
    mysql_user: str = "binfrix"
    mysql_password: str = ""
    mysql_database: str = "binfrix"
    mysql_unix_socket: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url

        password = quote_plus(self.mysql_password)
        user = quote_plus(self.mysql_user)

        if self.mysql_unix_socket.strip():
            socket_path = quote_plus(self.mysql_unix_socket.strip())
            return (
                f"mysql+pymysql://{user}:{password}@/{self.mysql_database}"
                f"?unix_socket={socket_path}&charset=utf8mb4"
            )

        return (
            f"mysql+pymysql://{user}:{password}@"
            f"{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
            f"?charset=utf8mb4"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
