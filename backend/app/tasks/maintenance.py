"""Maintenance and heartbeat tasks."""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.logging import get_logger
from app.worker import celery_app

log = get_logger(__name__)


async def _db_ping() -> "str":
    """Short-lived engine bound to the current loop: Celery tasks run with
    asyncio.run() per task, so a module-level shared engine breaks."""
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    finally:
        await engine.dispose()


@celery_app.task(name="maintenance.heartbeat")
def heartbeat() -> dict:
    """Prove the worker can reach the database and broker."""
    try:
        db_ok = asyncio.run(_db_ping())
    except Exception as exc:
        log.warning("heartbeat db check failed: %s", exc)
        db_ok = "failed"
    return {"worker": "alive", "db": db_ok}
