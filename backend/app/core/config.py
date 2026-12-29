from functools import lru_cache
from typing import List
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(raw_url: str) -> tuple[str, dict]:
    """Normalize Postgres connection URLs (including Neon SSL) for asyncpg."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+asyncpg" not in url:
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    connect_args: dict = {}

    sslmode = query_params.pop("sslmode", None)
    ssl_param = query_params.pop("ssl", None)
    query_params.pop("channel_binding", None)

    if sslmode in {"require", "verify-ca", "verify-full"} or ssl_param in {"true", "require", "1"}:
        connect_args["ssl"] = "require"

    # Neon PgBouncer (-pooler) uses transaction pooling; disable asyncpg statement cache to avoid prepared-statement collisions
    if parsed.hostname and "-pooler" in parsed.hostname:
        connect_args["statement_cache_size"] = 0

    rebuilt = urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(query_params),
            parsed.fragment,
        )
    )
    return rebuilt, connect_args


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "Messora"
    APP_ENV: str = "development"
    DEBUG: bool = True

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/messora"
    DIRECT_DATABASE_URL: str = ""
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE: int = 300
    DB_STATEMENT_TIMEOUT_MS: int = 5000
    ENABLE_DB_RLS: bool = False

    JWT_SECRET_KEY: str = "dev-secret-messora-change-me-in-production-32bytes"
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"

    def model_post_init(self, __context: object) -> None:
        if self.SECRET_KEY.strip() and self.JWT_SECRET_KEY == "dev-secret-messora-change-me-in-production-32bytes":
            object.__setattr__(self, "JWT_SECRET_KEY", self.SECRET_KEY.strip())
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    REFRESH_COOKIE_NAME: str = "messora_refresh_token"
    REFRESH_COOKIE_SECURE: bool = False

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    ALLOWED_ORIGINS: str = ""
    UPLOAD_DIR: str = "uploads"
    TIMEZONE: str = "Asia/Kolkata"

    # Media & QR Storage ('local' | 's3' | 'r2' | 'cloudinary')
    STORAGE_PROVIDER: str = ""
    STORAGE_BACKEND: str = "local"
    R2_ENDPOINT_URL: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_PUBLIC_BUCKET: str = "messora-public"
    R2_PRIVATE_BUCKET: str = "messora-private"
    R2_PUBLIC_BASE_URL: str = ""
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "ap-south-1"
    S3_BUCKET: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_PUBLIC_BASE_URL: str = ""
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    CLOUDINARY_UPLOAD_FOLDER: str = "messora/qr"

    # Rate Limiting & OTP
    REDIS_URL: str = ""
    OTP_PROVIDER: str = "console"

    # Phase 4 & 7+: Razorpay Payment Gateway & Route Split Settlements
    PAYMENT_PROVIDER: str = "mock"  # mock | razorpay | upi_manual
    RAZORPAY_MODE: str = "mock"
    RAZORPAY_KEY_ID: str = "rzp_test_messora_key"
    RAZORPAY_KEY_SECRET: str = "rzp_test_messora_secret_change_in_prod"
    RAZORPAY_WEBHOOK_SECRET: str = "rzp_webhook_messora_secret_change_in_prod"
    RAZORPAY_ROUTE_ENABLED: bool = False
    PLATFORM_COMMISSION_PERCENT: float = 2.0

    # Phase 6: Web Push (VAPID) & Internal Cron
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_SUBJECT: str = "mailto:support@messora.in"
    INTERNAL_CRON_SECRET: str = "messora-internal-cron-secret-dev"

    # Email OTP & SMTP ('dev' | 'smtp')
    EMAIL_OTP_PROVIDER: str = "dev"
    OTP_MAX_PER_EMAIL_PER_HOUR: int = 2
    OTP_COOLDOWN_SECONDS: int = 60
    SMTP_HOST: str = "127.0.0.1"
    SMTP_PORT: int = 25
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_STARTTLS: bool = False
    SMTP_USE_TLS: bool = False
    SMTP_FROM_EMAIL: str = "noreply@messora.in"
    SMTP_FROM_NAME: str = "Messora"

    @property
    def cors_origins_list(self) -> List[str]:
        default_cors = "http://localhost:5173,http://127.0.0.1:5173"
        if self.CORS_ORIGINS.strip() and self.CORS_ORIGINS.strip() != default_cors:
            raw = self.CORS_ORIGINS
        else:
            raw = self.ALLOWED_ORIGINS.strip() or self.CORS_ORIGINS
        origins = [origin.strip() for origin in raw.split(",") if origin.strip() and origin.strip() != "*"]
        return origins

    @property
    def is_development(self) -> bool:
        return self.APP_ENV.lower() in {"development", "dev", "test", "testing"}

    @property
    def effective_storage_provider(self) -> str:
        raw = (self.STORAGE_PROVIDER or self.STORAGE_BACKEND or "local").strip().lower()
        return raw if raw in {"local", "s3", "r2", "cloudinary"} else "local"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
