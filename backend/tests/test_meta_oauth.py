"""Meta integration tests: OAuth state, Graph client errors, token storage.

Graph interactions are simulated with a fake client (via monkeypatch of
GraphClient inside oauth module) - we never hit the live API in tests.
"""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import jwt
import pytest
import redis.asyncio as aioredis

from app.core.config import settings
from app.integrations.meta import oauth
from app.integrations.meta.client import (
    GraphClient,
    MetaAuthError,
    MetaError,
    MetaPermissionError,
    MetaRateLimitError,
    appsecret_proof,
)
from app.social_accounts.models import AccountStatus, OAuthToken, SocialPage

PASSWORD = "Sup3rSecret123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _setup_org_user(client_fixture, db_engine, email: str):
    """Register+login through public endpoints, then create an org."""
    reg = await client_fixture.post(
        "/auth/register", json={"email": email, "password": PASSWORD, "full_name": "T"}
    )
    assert reg.status_code == 201, reg.text
    async with _session_factory(db_engine)() as s:
        from sqlalchemy import update
        from app.db.registry import User

        await s.execute(update(User).where(User.email == email).values(is_verified=True))
        await s.commit()
    login = await client_fixture.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    org = await client_fixture.post("/organizations", json={"name": "Org"}, headers=headers)
    assert org.status_code == 201
    return headers, org.json()


# --- OAuth URL / state ------------------------------------------------------

def test_authorize_url_structure():
    url = oauth.authorize_url("state-token-xyz")
    assert url.startswith("https://www.facebook.com/")
    assert "dialog/oauth" in url
    assert "client_id=" in url
    assert "state=state-token-xyz" in url
    assert "pages_manage_posts" in url  # publishing permission present
    assert "pages_show_list" in url


async def test_state_consume_single_use():
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        state = await oauth.create_authorization_state(r, "u", "o")
        first = await oauth.consume_authorization_state(r, state)
        assert first["user_id"] == "u" and first["org_id"] == "o"
        import pytest as _p
        from fastapi import HTTPException

        with _p.raises(HTTPException):
            await oauth.consume_authorization_state(r, state)  # replay
    finally:
        await r.aclose()


# --- GraphClient error typing (httpx MockTransport) -------------------------

def _client_with(responses, token="act-token"):
    def handler(request):
        import httpx, json as _j

        path = request.url.path  # e.g. /v25.0/me with real version segment
        last_segment = path.rstrip("/").split("/")[-1]
        for probe_key, response in responses.items():
            probe_clean = probe_key.strip("/")
            if probe_clean == last_segment or path.endswith(probe_clean):
                return httpx.Response(response.get("status", 200), content=_j.dumps(response.get("json", {})).encode())
        return httpx.Response(200, content=b'{"data": []}')

    import httpx as _hx

    client = GraphClient(token)
    # swap transport for tests
    real = client.client
    _patched = _hx.AsyncClient(
        base_url="https://graph.facebook.com", timeout=5, transport=_hx.MockTransport(handler),
        headers={"Authorization": f"Bearer {token}"},
    )
    client.client = _patched
    return client, real


async def test_graphclient_auth_error():
    client, _ = _client_with({"/me": {"status": 401, "json": {"error": {"code": 102, "message": "session expired", "type": "OAuthException"}}}})
    try:
        import pytest as _p

        with _p.raises(MetaAuthError):
            await client.me()
    finally:
        await client.close()


async def test_graphclient_permission_error():
    client, _ = _client_with({"/me/accounts": {"status": 403, "json": {"error": {"code": 283, "message": "requires extended permission"}}}})
    try:
        import pytest as _p

        with _p.raises(MetaPermissionError):
            await client.accounts()
    finally:
        await client.close()


async def test_graphclient_rate_limit():
    client, _ = _client_with({"/me": {"status": 400, "json": {"error": {"code": 4, "message": "rate limit"}}}})
    try:
        import pytest as _p

        with _p.raises(MetaRateLimitError):
            await client.me()
    finally:
        await client.close()


def test_appsecret_proof_format():
    proof = appsecret_proof("test_token")
    assert len(proof) == 64
    assert all(c in "0123456789abcdef" for c in proof)


# --- Token encryption persistence (fake Graph) ------------------------------


class FakeGraphClient:
    calls = []

    token_in = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    def __init__(self, token, *a, **k):
        FakeGraphClient.token_in = token

    async def exchange_long_lived_user_token(self, short_token):
        return {"access_token": "LLP-USER-TOKEN", "expires_in": 5184000}

    async def debug_token(self, input_token):
        return {"user_id": "987654", "scopes": ["pages_show_list", "pages_manage_posts"]}

    async def me(self):
        return {"id": "987654", "name": "Owner Person"}

    async def accounts(self):
        return [
            {
                "id": "111222333",
                "name": "Brand Page A",
                "category": "Retail",
                "tasks": ["ANALYZE", "CREATE_CONTENT", "MODERATE"],
                "access_token": "PAGE-TOKEN-A",
            },
            {
                "id": "444555666",
                "name": "Brand Page B",
                "category": "Restaurant",
                "tasks": ["CREATE_CONTENT"],
                "access_token": "PAGE-TOKEN-B",
            },
        ]


async def test_connect_account_persists_encrypted_tokens(client, db_engine, unique_email, monkeypatch):
    monkeypatch.setattr(settings, "META_APP_ID", "test-app-id")
    monkeypatch.setattr(settings, "META_APP_SECRET", "test-app-secret")
    headers, org = await _setup_org_user(client, db_engine, unique_email)
    import uuid as _uuid

    from app.auth.dependencies import get_current_user, get_org_context
    from app.db.registry import User
    from app.organizations.models import Organization

    user_id = (await client.get("/auth/me", headers=headers)).json()["user"]["id"]
    org_id = org["id"]

    async def fake_user(db=None):
        async with _session_factory(db_engine)() as s:
            return await s.get(User, _uuid.UUID(user_id))

    monkeypatch.setattr(oauth, "GraphClient", FakeGraphClient)

    from sqlalchemy import select

    async with _session_factory(db_engine)() as s:
        user = await s.get(User, _uuid.UUID(user_id))
        org_obj = await s.get(Organization, _uuid.UUID(org_id))
        result = await oauth.connect_account(
            s, user_id=user.id, org_id=org_obj.id, short_lived_token="SHORT-TOKEN-1"
        )
        await s.commit()

    assert result["account_id"]
    assert len(result["discovered_pages"]) == 2
    assert result["granted_scopes"] == ["pages_show_list", "pages_manage_posts"]
    assert FakeGraphClient.token_in == "SHORT-TOKEN-1"

    async with _session_factory(db_engine)() as s:
        account_id = _uuid.UUID(result["account_id"])
        page_rows = (
            await s.execute(select(SocialPage).where(SocialPage.organization_id == org_obj.id))
        ).scalars().all()
        page_ids = {p.id for p in page_rows}
        from sqlalchemy import or_

        tokens = (
            await s.execute(
                select(OAuthToken).where(
                    or_(OAuthToken.social_account_id == account_id, OAuthToken.social_page_id.in_(page_ids))
                )
            )
        ).scalars().all()
        # 1 user account token + 2 page tokens
        assert len(tokens) == 3
        assert all(t.encrypted_token.startswith("v1:") for t in tokens)
        plaintexts = {t.encrypted_token for t in tokens}
        assert "PAGE-TOKEN-A" not in str(plaintexts)  # never stored plaintext

        # decrypt roundtrip for the page token (join on page identity, not row order)
        page_token_row = (
            await s.execute(
                select(OAuthToken)
                .join(SocialPage, OAuthToken.social_page_id == SocialPage.id)
                .where(SocialPage.external_page_id == "111222333")
            )
        ).scalars().first()
        from app.core import security as sec

        assert page_token_row is not None
        assert sec.decrypt_secret(page_token_row.encrypted_token) == "PAGE-TOKEN-A"

        pages = page_rows
        assert {p.external_page_id for p in pages} == {"111222333", "444555666"}
        assert all(p.organization_id == org_obj.id for p in pages)


async def test_connect_idempotent_by_external_user(client, db_engine, unique_email, monkeypatch):
    monkeypatch.setattr(settings, "META_APP_ID", "test-app-id")
    monkeypatch.setattr(settings, "META_APP_SECRET", "test-app-secret")
    headers, org = await _setup_org_user(client, db_engine, unique_email)
    import uuid as _uuid

    monkeypatch.setattr(oauth, "GraphClient", FakeGraphClient)
    from app.db.registry import User
    from app.organizations.models import Organization
    from sqlalchemy import select, func

    me = (await client.get("/auth/me", headers=headers)).json()
    user_id = me["user"]["id"]
    org_id = org["id"]

    async with _session_factory(db_engine)() as s:
        user = await s.get(User, _uuid.UUID(user_id))
        org_obj = await s.get(Organization, _uuid.UUID(org_id))
        await oauth.connect_account(s, user_id=user.id, org_id=org_obj.id, short_lived_token="SHORT-TOKEN-1")
        await s.commit()

    async with _session_factory(db_engine)() as s:
        user = await s.get(User, _uuid.UUID(user_id))
        org_obj = await s.get(Organization, _uuid.UUID(org_id))
        result = await oauth.connect_account(s, user_id=user.id, org_id=org_obj.id, short_lived_token="SHORT-TOKEN-2")
        await s.commit()
        # still one account (same external user id), page count stays 2
        count = await s.scalar(select(func.count(SocialPage.id)).where(SocialPage.organization_id == org_obj.id))
        assert count == 2
        pages = (await s.execute(select(SocialPage).where(SocialPage.organization_id == org_obj.id))).scalars().all()
        assert len({str(p.account_id) for p in pages}) == 1


# --- Webhooks ---------------------------------------------------------------

WEBHOOK_SECRET = "test-webhook-secret"


def _signed(payload: bytes) -> str:
    return "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha256).hexdigest()


async def test_webhook_invalid_signature_rejected(client, monkeypatch):
    monkeypatch.setattr(settings, "META_WEBHOOK_APP_SECRET", WEBHOOK_SECRET)
    payload = b'{"entry": [{"id": "111", "changes": []}]}'
    res = await client.post(
        "/integrations/webhooks/meta", content=payload,
        headers={"X-Hub-Signature-256": "sha256=deadbeef", "Content-Type": "application/json"},
    )
    assert res.status_code == 403


async def test_webhook_logs_valid_delivery_and_dedupes(client, db_engine, monkeypatch, unique_email):
    monkeypatch.setattr(settings, "META_WEBHOOK_APP_SECRET", WEBHOOK_SECRET)
    payload = (
        '{"entry": [{"id": "111", "changes": [{"field": "feed", "value": {"from": "u1", "item": "comment", "nonce": "'
        + unique_email
        + '"}}]}]}'
    ).encode()
    headers = {"X-Hub-Signature-256": _signed(payload), "Content-Type": "application/json"}
    res1 = await client.post("/integrations/webhooks/meta", content=payload, headers=headers)
    assert res1.status_code == 200
    assert res1.json()["stored"] == 1

    # Meta retries deliveries; duplicates must be deduplicated
    res2 = await client.post("/integrations/webhooks/meta", content=payload, headers=headers)
    assert res2.status_code == 200
    assert res2.json()["stored"] == 0


async def test_webhook_bad_signature_absent_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "META_WEBHOOK_APP_SECRET", WEBHOOK_SECRET)
    res = await client.post("/integrations/webhooks/meta", content=b"{}")
    assert res.status_code == 403
