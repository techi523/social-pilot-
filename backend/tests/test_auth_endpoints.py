"""Auth endpoint integration tests (real PostgreSQL)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import update, select

from app.core import security
from app.organizations.models import EmailToken, EmailTokenPurpose
from app.db.registry import User


async def _register(client, email: str) -> dict:
    reg = await client.post(
        "/auth/register",
        json={"email": email, "password": "Sup3rSecret123", "full_name": "Test User"},
    )
    assert reg.status_code == 201, reg.text
    return reg.json()


async def _verify_user(db_engine, email: str) -> None:
    """Endpoint tests short-circuit verification directly in DB; token flows
    are exercised separately in test_auth_flow.py."""
    session_factory = _session_factory(db_engine)
    async with session_factory() as s:
        await s.execute(update(User).where(User.email == email).values(is_verified=True))
        await s.commit()


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _register_and_login(client, db_engine, email: str) -> dict:
    await _register(client, email)
    await _verify_user(db_engine, email)
    login = await client.post(
        "/auth/login", json={"email": email, "password": "Sup3rSecret123"}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"token": token, "headers": {"Authorization": f"Bearer {token}"}}


async def test_register_validation(client):
    res = await client.post("/auth/register", json={"email": "bad", "password": "x"})
    assert res.status_code == 422


async def test_register_strength(client, unique_email):
    for pwd in ("nodigits", "1234567890", "short1"):
        res = await client.post(
            "/auth/register",
            json={"email": unique_email, "password": pwd, "full_name": "T"},
        )
        assert res.status_code == 422, pwd


async def test_register_duplicate_conflict(client, unique_email):
    body = {"email": unique_email, "password": "Sup3rSecret123", "full_name": "T"}
    assert (await client.post("/auth/register", json=body)).status_code == 201
    assert (await client.post("/auth/register", json=body)).status_code == 409


async def test_unverified_login_rejected(client, unique_email):
    await _register(client, unique_email)
    login = await client.post(
        "/auth/login", json={"email": unique_email, "password": "Sup3rSecret123"}
    )
    assert login.status_code == 403
    assert "verified" in login.json()["detail"].lower()


async def test_login_and_me(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    me = await client.get("/auth/me", headers=auth["headers"])
    assert me.status_code == 200
    body = me.json()
    assert body["user"]["email"] == unique_email
    assert body["user"]["is_verified"] is True
    assert body["memberships"] == []


async def test_wrong_password_rejected(client, db_engine, unique_email):
    await _register_and_login(client, db_engine, unique_email)
    bad = await client.post(
        "/auth/login", json={"email": unique_email, "password": "Wrong12345abc"}
    )
    assert bad.status_code == 401


async def test_unknown_user_401(client):
    res = await client.post(
        "/auth/login", json={"email": "ghost@nowhere.com", "password": "Whatever123"}
    )
    assert res.status_code == 401


async def test_me_requires_auth(client):
    res = await client.get("/auth/me")
    assert res.status_code == 401


async def test_tampered_token_rejected(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    bad = await client.get("/auth/me", headers={"Authorization": f"Bearer {auth['token'][:-3]}xyz"})
    assert bad.status_code == 401


async def test_refresh_flow(client, db_engine, unique_email):
    await _register(client, unique_email)
    await _verify_user(db_engine, unique_email)
    login = await client.post(
        "/auth/login", json={"email": unique_email, "password": "Sup3rSecret123"}
    )
    refresh_token = login.json()["refresh_token"]
    ref = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert ref.status_code == 200
    assert ref.json()["access_token"]
    assert ref.json()["refresh_token"]


async def test_logout_blacklists_refresh(client, db_engine, unique_email):
    await _register(client, unique_email)
    await _verify_user(db_engine, unique_email)
    login = await client.post(
        "/auth/login", json={"email": unique_email, "password": "Sup3rSecret123"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    refresh_token = login.json()["refresh_token"]
    out = await client.post("/auth/logout", json={"refresh_token": refresh_token}, headers=headers)
    assert out.status_code == 204
    reused = await client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert reused.status_code == 401


async def test_email_verification_full_flow(client, db_engine, unique_email):
    await _register(client, unique_email)
    # Create a fresh verification token via the service (returns plain token)
    from app.auth import service

    async with _session_factory(db_engine)() as s:
        user = (await s.execute(select(User).where(User.email == unique_email))).scalar_one()
        token = await service.issue_email_verification(s, user)
        await s.commit()

    res = await client.post("/auth/verify-email", json={"token": token})
    assert res.status_code == 200
    # replay must fail
    replay = await client.post("/auth/verify-email", json={"token": token})
    assert replay.status_code == 400
    res2 = await client.post(
        "/auth/login", json={"email": unique_email, "password": "Sup3rSecret123"}
    )
    assert res2.status_code == 200


async def test_expired_verification_rejected(client, db_engine, unique_email):
    await _register(client, unique_email)
    session_factory = _session_factory(db_engine)
    async with session_factory() as s:
        user = (await s.execute(select(User).where(User.email == unique_email))).scalar_one()
        expired = EmailToken(
            user_id=user.id,
            purpose=EmailTokenPurpose.EMAIL_VERIFY,
            token_hash=security_jwt_hash(f"expired-{unique_email}"),
            expires_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        s.add(expired)
        await s.commit()
    res = await client.post("/auth/verify-email", json={"token": f"expired-{unique_email}"})
    assert res.status_code == 400


def security_jwt_hash(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode()).hexdigest()
