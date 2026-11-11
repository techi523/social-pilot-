"""M11 hardening tests: security headers, rate limits, secret refusal."""

import pytest


async def test_security_headers_on_api_response(client):
    res = await client.post("/auth/register", json={})
    assert res.status_code in (400, 401, 422, 429)  # any response carries headers
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in res.headers["Content-Security-Policy"]
    assert res.headers["Cache-Control"] == "no-store"


async def test_headers_on_unauthorized_response(client):
    # even auth errors must not leak into shared caches
    res = await client.get("/content")
    assert res.status_code == 401
    assert res.headers.get("Cache-Control") == "no-store"
    assert res.headers.get("X-Frame-Options") == "DENY"


async def test_login_rate_limit_http_429(client, monkeypatch):
    import app.auth.router as auth_router
    from app.core.rate_limit import enforce_rate_limit

    calls = {"n": 0}

    async def enforced(request, bucket, limit, window_seconds, identifier=None):
        calls["n"] += 1
        if calls["n"] > 1:
            from fastapi import HTTPException, status

            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests")

    monkeypatch.setattr(auth_router, "enforce_rate_limit", enforced)
    body = {"email": "nobody@example.com", "password": "Whatever123"}
    first = await client.post("/auth/login", json=body)
    assert first.status_code in (401, 400)  # not 429 on first
    second = await client.post("/auth/login", json=body)
    assert second.status_code == 429


async def test_production_refuses_weak_database_url():
    from app.core.config import Settings

    with pytest.raises(ValueError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="x" * 32,
            ENCRYPTION_KEY="y" * 32,
            DATABASE_URL="postgresql+asyncpg://u:change_me@db/db",
        )
