"""Shared helpers for integration tests against the real PostgreSQL."""

import asyncio
import uuid
from collections.abc import AsyncIterator

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

from app.core.db import get_db


@pytest.fixture
async def db_engine() -> AsyncIterator[AsyncEngine]:
    """Per-test engine (loop-bound correctly; NullPool avoids cross-loop reuse)."""
    import os

    url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://socialpilot:socialpilot_dev_pw@postgres:5432/socialpilot",
    )
    engine = create_async_engine(url, poolclass=NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def client(db_engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    """HTTP client bound to the app with an org-isolated DB session factory."""
    from app.main import app

    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)

    async def _get_db() -> AsyncIterator:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _get_db
    transport = ASGITransport(app=app, client=("203.0.113.9", 47000))
    async with AsyncClient(transport=transport, base_url="http://test/api/v1") as ac:
        yield ac
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def unique_email() -> str:
    return f"test-{uuid.uuid4().hex[:10]}@example.com"


@pytest_asyncio.fixture(autouse=True)
async def clear_rate_limit_windows():
    """Inter-test isolation: flush fixed-window rate limit buckets."""
    import redis.asyncio as aioredis

    from app.core.config import settings

    r = aioredis.from_url(settings.REDIS_URL)
    try:
        keys = [k async for k in r.scan_iter("rl:*")]
        if keys:
            await r.delete(*keys)
    finally:
        await r.aclose()
    yield
