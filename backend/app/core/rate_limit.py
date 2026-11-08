"""Fixed-window rate limiting backed by Redis.

Scoped to (identifier, bucket). Limit failures fail-open with a warning
(losing rate limiting is better than an outage caused by redis blips),
but must never do so silently in production metrics.
"""

import asyncio
import time

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger

log = get_logger(__name__)

_cached_client = None
_cached_loop = None


def _get_redis():
    """Loop-aware cached redis client.

    Reusable across requests within one event loop (the server case), but
    rebuilt per loop so pytest-asyncio's per-test loops don't collide with
    pooled connections created on a previous loop.
    """
    global _cached_client, _cached_loop
    loop = asyncio.get_running_loop()
    if _cached_client is None or _cached_loop is not loop:
        import redis.asyncio as aioredis

        from app.core.config import settings

        _cached_loop = loop
        _cached_client = aioredis.from_url(
            settings.REDIS_URL, socket_connect_timeout=1, socket_keepalive=True
        )
    return _cached_client


async def _hit(key: str, limit: int, window_seconds: int) -> tuple[int, int]:
    r = _get_redis()
    window_id = int(time.time()) // window_seconds
    rkey = f"rl:{key}:{window_id}"
    try:
        pipe = r.pipeline()
        pipe.incr(rkey)
        pipe.expire(rkey, window_seconds + 1)
        current, _ = await pipe.execute()
        return int(current), limit
    except Exception as exc:  # noqa: BLE001 - fail open
        log.warning("rate limiter unavailable (%s); failing open", exc)
        return 0, limit


async def enforce_rate_limit(
    request: Request,
    bucket: str,
    limit: int,
    window_seconds: int,
    identifier: str | None = None,
) -> None:
    client = identifier or (request.client.host if request.client else "unknown")
    current, cap = await _hit(f"{bucket}:{client}", limit, window_seconds)
    if current > cap:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests; slow down",
        )
