"""Meta OAuth: authorize URL, state, code exchange, persistence.

Security properties:
- state is a server-generated opaque nonce stored in Redis bound to
  (user_id, org_id), single-use, short expiry.
- redirect URI is validated against exact configured value.
- tokens stored AES-256-GCM encrypted; page tokens never leave the server.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from cryptography.exceptions import InvalidTag
from fastapi import HTTPException
import jwt as pyjwt

from app.core import security
from app.core.config import settings
from app.core.db import AsyncSession
from app.core.logging import get_logger
from app.integrations.meta.client import GraphClient, MetaAuthError
from app.social_accounts.models import (
    AccountStatus,
    OAuthToken,
    OAuthTokenPurpose,
    SocialAccount,
    SocialPage,
    TokenType,
)

log = get_logger(__name__)

GRAPH_BASE_URL = "https://www.facebook.com"

DEFAULT_OAUTH_SCOPES = [
    "public_profile",
    "email",
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_metadata",
    "pages_manage_posts",
    "pages_read_user_content",
    "pages_manage_engagement",
]


def redir_uri() -> str:
    uri = settings.META_REDIRECT_URI
    if not uri:
        raise HTTPException(status_code=500, detail="META_REDIRECT_URI not configured")
    return uri


def state_key(state: str) -> str:
    return f"oauth_state:{state}"


async def create_authorization_state(redis_client, user_id: uuid.UUID, org_id: uuid.UUID) -> str:
    state = secrets.token_urlsafe(24)
    payload = {"user_id": str(user_id), "org_id": str(org_id)}
    await redis_client.set(state_key(state), __import__("json").dumps(payload), ex=600)
    return state


async def consume_authorization_state(redis_client, state: str) -> dict:
    import json

    raw = await redis_client.get(state_key(state))
    if raw is None:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    data = json.loads(raw)
    await redis_client.delete(state_key(state))
    return data


def authorize_url(state: str, scopes: list[str] | None = None) -> str:
    params = {
        "client_id": settings.META_APP_ID,
        "redirect_uri": redir_uri(),
        "state": state,
        "response_type": "code",
        "scope": ",".join(scopes or DEFAULT_OAUTH_SCOPES),
    }
    query = urlencode(params)
    return f"{GRAPH_BASE_URL}/{settings.META_GRAPH_API_VERSION}/dialog/oauth?{query}"


async def exchange_code(code: str) -> dict:
    """Server-side authorization-code exchange. Returns access_token body."""
    params = {
        "client_id": settings.META_APP_ID,
        "client_secret": settings.META_APP_SECRET,
        "redirect_uri": redir_uri(),
        "code": code,
    }
    async with httpx.AsyncClient(base_url="https://graph.facebook.com", timeout=20) as client:
        res = await client.get("/oauth/access_token", params=params)  # no version needed
        body = res.json()
    if res.status_code >= 400 or "access_token" not in body:
        msg = body.get("error", {}).get("message", "authorization code exchange failed")
        raise HTTPException(status_code=400, detail=f"Meta OAuth error: {msg}")
    return body


async def connect_account(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    short_lived_token: str,
) -> dict:
    """Exchange + extend the token, discover pages, persist everything."""
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        raise HTTPException(
            status_code=503,
            detail="Meta integration is not configured (awaiting META_APP_ID / META_APP_SECRET credentials)",
        )
    async with GraphClient(short_lived_token) as client:
        long_lived = await client.exchange_long_lived_user_token(short_lived_token)
        access_token = long_lived["access_token"]
        expires_in = long_lived.get("expires_in")  # seconds

        debug = await client.debug_token(access_token)
        granted_scopes = debug.get("scopes", [])
        token_user_id = debug.get("user_id")

        # the profile for the connected identity
        me = await client.me()
        pages = await client.accounts()

    # Persist -------------------------------------------------------------
    account = (
        await db.execute(
            db_query_social_account(org_id, token_user_id or me["id"])
        )
    ).scalar_one_or_none()
    if account is None:
        account = SocialAccount(
            organization_id=org_id,
            platform="facebook",
            external_user_id=token_user_id or me["id"],
            name=me.get("name", ""),
            connected_by_user_id=user_id,
            status=AccountStatus.ACTIVE,
        )
        db.add(account)
        await db.flush()
    else:
        account.status = AccountStatus.ACTIVE
        account.connected_by_user_id = user_id
        account.name = me.get("name", account.name)

    encrypted_user_token = security.encrypt_secret(access_token)
    now = datetime.now(UTC)
    account_token = OAuthToken(
        social_account_id=account.id,
        social_page_id=None,
        purpose=OAuthTokenPurpose.ACCOUNT_TOKEN,
        encrypted_token=encrypted_user_token,
        expires_at=now + timedelta(seconds=(expires_in or 0)) if expires_in else None,
        scopes=granted_scopes,
        last_refreshed_at=now,
    )
    db.add(account_token)

    discovered = []
    for page in pages:
        external_id = str(page["id"])
        existing_page = (
            await db.execute(
                db_query_social_page(org_id, external_id)
            )
        ).scalar_one_or_none()
        if existing_page is None:
            social_page = SocialPage(
                organization_id=org_id,
                account_id=account.id,
                external_page_id=external_id,
                name=page.get("name", ""),
                category=page.get("category", "") or "",
                username=page.get("username"),
                tasks=page.get("tasks", []) or [],
                is_selected=False,
                status=AccountStatus.ACTIVE,
            )
            db.add(social_page)
        else:
            social_page = existing_page
            social_page.name = page.get("name", social_page.name)
            social_page.category = page.get("category", "") or social_page.category
            social_page.tasks = page.get("tasks", []) or []
        await db.flush()

        # store page token (unique per page/app/user combination)
        if page.get("access_token"):
            db.add(
                OAuthToken(
                    social_account_id=None,
                    social_page_id=social_page.id,
                    purpose=OAuthTokenPurpose.PAGE_TOKEN,
                    encrypted_token=security.encrypt_secret(page["access_token"]),
                    expires_at=None,
                    scopes=granted_scopes,
                    last_refreshed_at=now,
                )
            )
        discovered.append({
            "external_page_id": external_id,
            "name": page.get("name", ""),
            "tasks": page.get("tasks", []),
        })

    await db.flush()
    return {
        "account_id": str(account.id),
        "user": {"id": me["id"], "name": me.get("name", "")},
        "granted_scopes": granted_scopes,
        "discovered_pages": discovered,
    }


def db_query_social_account(org_id, external_user_id):
    from sqlalchemy import select

    return select(SocialAccount).where(
        SocialAccount.organization_id == org_id,
        SocialAccount.platform == "facebook",
        SocialAccount.external_user_id == str(external_user_id),
    )


def db_query_social_page(org_id, external_page_id):
    from sqlalchemy import select

    return select(SocialPage).where(
        SocialPage.organization_id == org_id,
        SocialPage.external_page_id == str(external_page_id),
    )


async def decrypt_page_token(db: AsyncSession, page: SocialPage) -> str:
    """Load + decrypt the current page token. Raises 409 if unconfigured."""
    from sqlalchemy import select

    res = await db.execute(
        select(OAuthToken)
        .where(OAuthToken.social_page_id == page.id)
        .order_by(OAuthToken.created_at.desc())
    )
    token = res.scalars().first()
    if token is None:
        raise HTTPException(status_code=409, detail="Page token missing; reconnect the account")
    try:
        return security.decrypt_secret(token.encrypted_token)
    except (InvalidTag, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Stored token failed integrity check; reconnect") from exc
