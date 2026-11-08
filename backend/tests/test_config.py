"""Configuration validation tests (production guardrails)."""

import base64
import os

import pytest

from app.core.config import Settings


def _production_overrides(**extra):
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    base = dict(
        APP_ENV="production",
        SECRET_KEY="a-strong-production-secret-key-0123456789abcdef",
        JWT_SECRET_KEY="jwt-prod-secret-0123456789abcedfgh",
        ENCRYPTION_KEY=key,
        DATABASE_URL="postgresql+asyncpg://sp:realpw@postgres:5432/socialpilot",
        DATABASE_SYNC_URL="postgresql://sp:realpw@postgres:5432/socialpilot",
        META_APP_ID="123",  # non-empty so configs that need it validate
        META_APP_SECRET="meta-secret",
    )
    base.update(extra)
    return base


def test_production_requires_secrets():
    with pytest.raises(ValueError):
        Settings(
            APP_ENV="production",
            SECRET_KEY="",
            JWT_SECRET_KEY="",
            ENCRYPTION_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode(),
            DATABASE_URL="postgresql+asyncpg://sp:pw@db/x",
        )


def test_production_requires_encryption_key():
    with pytest.raises(ValueError):
        Settings(
            APP_ENV="production",
            SECRET_KEY="s" * 20,
            JWT_SECRET_KEY="j" * 20,
            ENCRYPTION_KEY="",
            DATABASE_URL="postgresql+asyncpg://sp:pw@db/x",
        )


def test_production_rejects_default_db_password():
    with pytest.raises(ValueError):
        Settings(
            APP_ENV="production",
            SECRET_KEY="s" * 20,
            JWT_SECRET_KEY="j" * 20,
            ENCRYPTION_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode(),
            DATABASE_URL="postgresql+asyncpg://sp:change_me@db/x",
        )


def test_valid_production_settings_accepted():
    s = Settings(**_production_overrides(SECURE_COOKIES=True))
    assert s.APP_ENV == "production"
    assert s.ENCRYPTION_KEY


def test_jwt_secret_falls_back_to_secret_key_in_dev():
    s = Settings(
        APP_ENV="development",
        SECRET_KEY="dev-secret-1234567890",
        JWT_SECRET_KEY="",
    )
    assert s.JWT_SECRET_KEY == "dev-secret-1234567890"


def test_cors_origins_parsing():
    s = Settings(CORS_ORIGINS="http://a.com, http://b.com ,")
    assert s.cors_origins == ["http://a.com", "http://b.com"]
