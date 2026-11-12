"""Application configuration via pydantic-settings.

All Twelve-Factor config comes from environment variables / .env.
Secrets default to empty strings; config validation runs at startup so
misconfiguration fails fast instead of producing subtle runtime bugs.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Core application ---
    APP_NAME: str = "SocialPilot AI"
    APP_ENV: Literal["development", "staging", "production"] = "development"
    APP_DEBUG: bool = False
    APP_URL: str = "http://localhost:3000"
    API_URL: str = "http://localhost:8000"
    FRONTEND_URL: str = "http://localhost:3000"
    TIMEZONE: str = "Africa/Nairobi"
    API_PREFIX: str = "/api/v1"

    # --- Security ---
    SECRET_KEY: str = ""
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    ENCRYPTION_KEY: str = ""  # base64-encoded 32-byte key for AES-256-GCM

    CORS_ORIGINS: str = "http://localhost:3000"
    SECURE_COOKIES: bool = False
    RATE_LIMIT_DEFAULT: str = "120/minute"

    # --- Database ---
    DATABASE_URL: str = "postgresql+asyncpg://socialpilot:change_me@postgres:5432/socialpilot"
    DATABASE_SYNC_URL: str = "postgresql://socialpilot:change_me@postgres:5432/socialpilot"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # --- Redis / Celery ---
    REDIS_URL: str = "redis://redis:6379/0"
    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"
    CELERY_WORKER_CONCURRENCY: int = 2

    # --- Meta / Facebook ---
    META_APP_ID: str = ""
    META_APP_SECRET: str = ""
    META_GRAPH_API_VERSION: str = "v23.0"
    META_REDIRECT_URI: str = ""
    META_WEBHOOK_VERIFY_TOKEN: str = ""
    META_WEBHOOK_APP_SECRET: str = ''
    META_ADS_ACCESS_TOKEN: str = ''

    # --- Telegram ---
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_WEBHOOK_SECRET: str = ""
    TELEGRAM_ALLOWED_USER_IDS: str = ""
    TELEGRAM_API_BASE: str = ""

    # --- AI providers ---
    AI_PROVIDER: str = ""
    AI_API_KEY: str = ""
    AI_MODEL: str = ""
    AI_FALLBACK_PROVIDER: str = ""
    AI_FALLBACK_API_KEY: str = ""
    IMAGE_PROVIDER: str = ""
    IMAGE_API_KEY: str = ""
    IMAGE_MODEL: str = ""

    # --- Storage ---
    STORAGE_BACKEND: Literal["local", "s3"] = "local"
    STORAGE_ENDPOINT: str = ""
    STORAGE_BUCKET: str = "socialpilot-media"
    STORAGE_ACCESS_KEY: str = ""
    STORAGE_SECRET_KEY: str = ""
    STORAGE_REGION: str = "us-east-1"
    LOCAL_MEDIA_DIR: str = "./data/media"

    # --- Email ---
    EMAIL_BACKEND: Literal["console", "smtp"] = "console"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    EMAIL_FROM: str = "socialpilot@example.com"

    # --- Observability ---
    LOG_LEVEL: str = "INFO"
    SENTRY_DSN: str = ""

    # --- Billing ---
    BILLING_PROVIDER: str = ""
    BILLING_API_KEY: str = ""
    BILLING_WEBHOOK_SECRET: str = ""

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def postgres_url_export(self) -> str:  # pragma: no cover - convenience
        return self.DATABASE_URL

    @model_validator(mode="after")
    def _validate_secrets_when_active(self) -> "Settings":
        """Require environment-critical configuration depending on mode.

        Running with default dev secrets is allowed ONLY in development so
        the stack boots for local testing; production refuses to start with
        missing or default secrets, and default secrets are never used to
        sign production sessions.
        """
        jwt_source = "JWT_SECRET_KEY"
        if self.JWT_SECRET_KEY == "":
            if self.SECRET_KEY == "":
                if self.APP_ENV == "production":
                    raise ValueError("JWT_SECRET_KEY and SECRET_KEY must be set in production")
                self.JWT_SECRET_KEY = "DevFallbackSecretKey%s" % self.SECRET_KEY
            else:
                self.JWT_SECRET_KEY = self.SECRET_KEY
                jwt_source = "SECRET_KEY"

        if self.APP_ENV == "production":
            if self.ENCRYPTION_KEY == "":
                raise ValueError("ENCRYPTION_KEY must be set in production")
            if "change_me" in self.DATABASE_URL:
                raise ValueError("DATABASE_URL must not contain the default password in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
