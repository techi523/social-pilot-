"""Health, readiness and operational status endpoints.

- /health answers "is this process alive" (no dependencies checked).
- /ready checks database and redis connectivity and integration configuration.
- /status gives operators a machine-readable component summary.
"""

import platform
import time

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine
from app.core.logging import get_logger

router = APIRouter(tags=["system"])
log = get_logger(__name__)

START_TIME_EPOCH = int(time.time())


def app_version() -> str:
    return "1.0.0-alpha.1"


@router.get("/health")
async def health() -> dict:
    """Liveness probe — the process is up. Never touches dependencies."""
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "env": settings.APP_ENV,
        "version": app_version(),
        "uptime_seconds": int(time.time()) - START_TIME_EPOCH,
    }


async def _check_postgres() -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:
        log.warning("postgres readiness check failed: %s", exc)
        return "failed"


async def _check_redis() -> str:
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        try:
            await client.ping()
        finally:
            await client.aclose()
        return "ok"
    except Exception as exc:
        log.warning("redis readiness check failed: %s", exc)
        return "failed"


def _integration_status() -> dict[str, str]:
    """Report which external integrations are configured.

    Honest status: "configured" means credentials are present, NOT verified live.
    """
    return {
        "meta": "configured" if (settings.META_APP_ID and settings.META_APP_SECRET) else "not_configured",
        "telegram": "configured" if settings.TELEGRAM_BOT_TOKEN else "not_configured",
        "ai": "configured" if (settings.AI_PROVIDER and settings.AI_API_KEY) else "not_configured",
        "image": "configured" if (settings.IMAGE_PROVIDER and settings.IMAGE_API_KEY) else "not_configured",
        "email": "configured" if settings.EMAIL_BACKEND == "smtp" and settings.SMTP_HOST else "console",
        "billing": "disabled" if not settings.BILLING_PROVIDER else "configured",
    }


@router.get("/ready")
async def ready(response: Response) -> dict:
    """Readiness probe — dependencies reachable."""
    db_status, redis_status = await _check_postgres(), await _check_redis()
    all_ok = db_status == "ok" and redis_status == "ok"
    return_dict = {
        "status": "ok" if all_ok else "degraded",
        "components": {"postgres": db_status, "redis": redis_status},
        "integrations": _integration_status(),
    }
    if not all_ok:
        log.info("readiness degraded: %s", return_dict["components"])
    response.status_code = 200
    return return_dict


@router.get("/status")
async def status() -> dict:
    return {
        "api_version": "v1",
        "app_version": app_version(),
        "env": settings.APP_ENV,
        "python": platform.python_version(),
        "graph_api_version": settings.META_GRAPH_API_VERSION,
        "started_epoch": START_TIME_EPOCH,
        "integrations": _integration_status(),
    }
