"""Meta OAuth endpoints and webhook handling: /api/v1/integrations/meta/*"""

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, get_org_context, require_permission
from app.core import security
from app.core.audit import record_audit
from app.core.config import settings
from app.core.db import get_db, AsyncSessionLocal
from app.core.logging import get_logger
from app.core.rbac import Permission
from app.integrations.meta.client import GraphClient, MetaAuthError
from app.integrations.meta import oauth
from app.social_accounts.models import (
    AccountStatus,
    OAuthToken,
    SocialAccount,
    SocialPage,
    WebhookEvent,
)
from app.users.models import User

router = APIRouter(prefix="/integrations/meta", tags=["integrations"])
webhook_router = APIRouter(prefix="/integrations/webhooks", tags=["webhooks"])
log = get_logger(__name__)


def _redis():
    return aioredis.from_url(settings.REDIS_URL)


@router.get("/connect")
async def connect(
    ctx=Depends(require_permission(Permission.PAGE_CONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Initiate OAuth: returns the Meta authorization URL the frontend must
    redirect to (single-use state validated on the callback)."""
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        raise HTTPException(
            status_code=503,
            detail="Meta integration is not configured. Add META_APP_ID and META_APP_SECRET to your environment.",
        )
    r = _redis()
    try:
        state = await oauth.create_authorization_state(r, ctx.user.id, ctx.organization.id)
    finally:
        await r.aclose()
    await record_audit(
        db,
        "meta.oauth_started",
        "social_account",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
    )
    return {"authorization_url": oauth.authorize_url(state), "state": state}


@router.get("/callback")
async def callback(code: str = "", state: str = "") -> dict:
    """Meta redirects here after consent. Validates state (single-use),
    exchanges the code, extends the token and discovers pages."""
    if not state:
        raise HTTPException(status_code=400, detail="Missing OAuth state")
    if not code:
        raise HTTPException(status_code=400, detail="Authorization was denied or the code is missing")

    r = _redis()
    try:
        grant = await oauth.consume_authorization_state(r, state)
    finally:
        await r.aclose()

    token_body = await oauth.exchange_code(code)

    async with AsyncSessionLocal() as db:
        result = await oauth.connect_account(
            db,
            user_id=uuid.UUID(grant["user_id"]),
            org_id=uuid.UUID(grant["org_id"]),
            short_lived_token=token_body["access_token"],
        )
        await db.commit()
    return result


@router.get("/status")
async def integration_status(user: User = Depends(get_current_user)) -> dict:
    configured = bool(settings.META_APP_ID and settings.META_APP_SECRET)
    return {
        "provider": "meta",
        "graph_api_version": settings.META_GRAPH_API_VERSION,
        "configured": configured,
        "note": "configured means credentials are present; use /connect to authorize an account",
    }


@router.delete("/disconnect")
async def disconnect(
    account_id: str,
    ctx=Depends(require_permission(Permission.PAGE_DISCONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        account_uuid = uuid.UUID(account_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid account id")
    account = await db.get(SocialAccount, account_uuid)
    if account is None or account.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Account not found")
    account.status = AccountStatus.REVOKED
    account.disconnected_at = datetime.now(UTC)
    res = await db.execute(select(SocialPage).where(SocialPage.account_id == account.id))
    for page in res.scalars():
        page.status = AccountStatus.REVOKED
        page.is_selected = False
    await record_audit(
        db,
        "meta.account_disconnected",
        "social_account",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(account.id),
    )
    return {"disconnected": str(account.id)}


@router.post("/recheck-auth")
async def recheck_auth(ctx=Depends(get_org_context), db: AsyncSession = Depends(get_db)) -> dict:
    """Re-verify every connected account health using stored tokens."""
    accounts = (
        await db.execute(
            select(SocialAccount).where(
                SocialAccount.organization_id == ctx.organization.id,
                SocialAccount.status == AccountStatus.ACTIVE,
            )
        )
    ).scalars().all()
    statuses = []
    for account in accounts:
        token = (
            await db.execute(
                select(OAuthToken)
                .where(OAuthToken.social_account_id == account.id)
                .order_by(OAuthToken.created_at.desc())
            )
        ).scalars().first()
        if token is None:
            account.status = AccountStatus.ERROR
            statuses.append({"account_id": str(account.id), "status": "missing_token"})
            continue
        try:
            decrypted = security.decrypt_secret(token.encrypted_token)
            async with GraphClient(decrypted) as client:
                await client.me()
            account.status = AccountStatus.ACTIVE
            account.last_health_check = datetime.now(UTC)
            statuses.append({"account_id": str(account.id), "status": "active"})
        except MetaAuthError:
            account.status = AccountStatus.EXPIRED
            statuses.append({"account_id": str(account.id), "status": "expired", "action": "reauthorize"})
        except Exception as exc:
            account.status = AccountStatus.ERROR
            statuses.append({"account_id": str(account.id), "status": "error", "message": str(exc)[:200]})
    await db.flush()
    return {"accounts": statuses}


# --- Webhooks ---------------------------------------------------------------

@webhook_router.get("/meta")
async def verify_webhook(hub_mode: str = "", hub_verify_token: str = "", hub_challenge: str = ""):
    if hub_mode == "subscribe" and settings.META_WEBHOOK_VERIFY_TOKEN and hub_verify_token == settings.META_WEBHOOK_VERIFY_TOKEN:
        return int(hub_challenge) if hub_challenge.isdigit() else hub_challenge
    raise HTTPException(status_code=403, detail="Webhook verification failed")


def _signature_ok(payload_bytes: bytes, header_sig: str) -> bool:
    if not settings.META_WEBHOOK_APP_SECRET or not header_sig:
        return False
    expected = "sha256=" + hmac.new(
        settings.META_WEBHOOK_APP_SECRET.encode(), payload_bytes, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, header_sig)


@webhook_router.post("/meta", status_code=status.HTTP_200_OK)
async def receive_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    sig_ok = _signature_ok(raw, signature)
    try:
        payload = json.loads(raw if raw else b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    if not sig_ok:
        log.warning("meta webhook rejected: invalid signature")
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    entries = payload.get("entry", [])
    if not isinstance(entries, list):
        entries = []
    deliveries = []
    for entry in entries:
        page_id = str(entry.get("id", ""))
        for change in entry.get("changes", []):
            change_json = json.dumps(change, sort_keys=True)
            event_id = f"{page_id}:{change.get('field', '')}:{hashlib.sha256(change_json.encode()).hexdigest()[:32]}"
            deliveries.append(
                {"page_id": page_id, "field": change.get("field", ""), "event_id": event_id, "value": change.get("value", {})}
            )

    # Idempotent ingestion: deduplicate against persisted events, then insert
    # only the new ones (Meta redelivers frequently).
    ids = [d["event_id"] for d in deliveries]
    existing_ids = set(
        (await db.execute(select(WebhookEvent.external_event_id).where(WebhookEvent.external_event_id.in_(ids))))
        .scalars().all()
    ) if ids else set()
    stored = 0
    for d in deliveries:
        if d["event_id"] in existing_ids:
            continue
        db.add(
            WebhookEvent(
                source="meta",
                external_event_id=d["event_id"],
                signature_valid=True,
                payload={"page_id": d["page_id"], "field": d["field"], "value": d["value"]},
            )
        )
        stored += 1
    try:
        await db.commit()
    except Exception:
        # Race with a concurrent delivery of the same events: keep 0
        await db.rollback()
        stored = 0
    if stored:
        from app.worker import celery_app

        celery_app.send_task("community.process_webhook_events")
    return {"received": len(deliveries), "stored": stored, "status": "accepted"}


@webhook_router.get("/ping")
async def webhook_ping():
    return {"status": "ok"}
