"""Page Factory: eligibility check, assisted creation, branding, strategy."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_org_context, require_permission
from app.core.audit import record_audit
from app.core.config import settings
from app.core.db import get_db
from app.core.rbac import Permission
from app.integrations.meta.client import GraphClient, MetaAuthError, MetaError, MetaPermissionError
from app.integrations.meta.oauth import decrypt_page_token
from app.page_factory.models import PageCreationRequest, PageCreationStatus
from app.social_accounts.models import AccountStatus, SocialPage

router = APIRouter(prefix="/page-factory", tags=["page-factory"])

FB_CREATE_URL = "https://www.facebook.com/pages/create"


# --- Schemas ----------------------------------------------------------------

class CreationRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    about: str | None = Field(default=None, max_length=10000)
    website: str | None = Field(default=None, max_length=400)
    contact_phone: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=320)
    location: dict | None = None
    branding: dict | None = None
    initial_strategy: dict | None = None

    @field_validator("website")
    @classmethod
    def website_scheme(cls, v):
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("website must start with http(s)://")
        return v


class StrategyBody(BaseModel):
    """Per-Page content strategy (drives the AI content engine)."""

    model_config = ConfigDict(extra="forbid")

    pillars: list[str] = Field(default_factory=list, max_length=12)
    tone: str | None = Field(default=None, max_length=120)
    target_audience: str | None = Field(default=None, max_length=1000)
    posting_frequency: str | None = Field(default=None, max_length=40)   # e.g. "3x/week"
    languages: list[str] | None = None
    welcome_post_brief: str | None = Field(default=None, max_length=1000)


# --- Eligibility ------------------------------------------------------------

@router.get("/eligibility")
async def eligibility(ctx=Depends(get_org_context), db: AsyncSession = Depends(get_db)) -> dict:
    """Honest report on whether our connected app may create Pages via the API.

    Meta's current contract (Graph API, POST /{user_id}/accounts creation on
    the accounts edge) only permits Page creation for test users or Facebook
    Partner allowlisted apps; regular apps cannot create pages on behalf of
    real users. The assisted manual flow is therefore the default.
    """
    configured = bool(settings.META_APP_ID and settings.META_APP_SECRET)
    return {
        "direct_api_creation_available": False,  # unless Meta allowlists this app
        "reason": (
            "Meta restricts Graph API Page creation to test users and Partner-"
            "allowlisted applications. If Meta grants allowlisting for this app, "
            "update the Page Factory module and enable manual attempts."
        ),
        "api_version": settings.META_GRAPH_API_VERSION,
        "meta_configured": configured,
        "manual_creation_url": FB_CREATE_URL,
        "supported_flow": "assisted_manual_creation",
        "auto_setup_after_connection": [
            "brand_profile",
            "content_strategy",
            "welcome_post_draft",
            "content_calendar_draft",
        ],
    }


# --- Creation requests ------------------------------------------------------

def _serialize(r: PageCreationRequest) -> dict:
    return {
        "id": str(r.id),
        "organization_id": str(r.organization_id),
        "page_name": r.page_name,
        "category": r.category,
        "description": r.description,
        "about": r.about,
        "website": r.website,
        "contact_phone": r.contact_phone,
        "contact_email": r.contact_email,
        "location": r.location,
        "branding": r.branding,
        "initial_strategy": r.initial_strategy,
        "status": r.status.value,
        "api_attempt_at": r.api_attempt_at.isoformat() if r.api_attempt_at else None,
        "api_attempt_error": r.api_attempt_error,
        "connected_page_id": str(r.connected_page_id) if r.connected_page_id else None,
        "manual_steps_completed": r.manual_steps_completed or [],
        "manual_creation_url": FB_CREATE_URL,
        "created_at": r.created_at.isoformat(),
    }


@router.post("/requests", status_code=status.HTTP_201_CREATED)
async def create_request(
    body: CreationRequestBody,
    ctx=Depends(require_permission(Permission.PAGE_CONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    request = PageCreationRequest(
        organization_id=ctx.organization.id,
        requested_by=ctx.user.id,
        page_name=body.page_name.strip(),
        category=body.category.strip(),
        description=body.description,
        about=body.about,
        website=body.website,
        contact_phone=body.contact_phone,
        contact_email=body.contact_email,
        location=body.location,
        branding=body.branding,
        initial_strategy=body.initial_strategy,
        # API creation is not available for standard apps (verified); park as
        # awaiting manual creation with the assisted checklist.
        status=PageCreationStatus.AWAITING_MANUAL_CREATION,
    )
    db.add(request)
    await db.flush()
    await record_audit(
        db, "page_factory.request_created", "page_creation_request",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(request.id),
        context={"page_name": request.page_name},
    )
    return _serialize(request)


@router.get("/requests")
async def list_requests(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.execute(
            select(PageCreationRequest)
            .where(PageCreationRequest.organization_id == ctx.organization.id)
            .order_by(PageCreationRequest.created_at.desc())
        )
    ).scalars().all()
    return [_serialize(r) for r in rows]


@router.get("/requests/{request_id}")
async def get_request(
    request_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    r = await db.get(PageCreationRequest, request_id)
    if r is None or r.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Creation request not found")
    return _serialize(r)


@router.patch("/requests/{request_id}")
async def update_request(
    request_id: uuid.UUID,
    body: CreationRequestBody,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    r = await db.get(PageCreationRequest, request_id)
    if r is None or r.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Creation request not found")
    r.page_name = body.page_name.strip()
    r.category = body.category.strip()
    r.description = body.description
    r.about = body.about
    r.website = body.website
    r.contact_phone = body.contact_phone
    r.contact_email = body.contact_email
    r.location = body.location
    r.branding = body.branding
    r.initial_strategy = body.initial_strategy
    await db.flush()
    await record_audit(
        db, "page_factory.request_updated", "page_creation_request",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(r.id),
    )
    return _serialize(r)


@router.post("/requests/{request_id}/complete-manual-step")
async def complete_manual_step(
    request_id: uuid.UUID,
    req: Request,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Tick off assisted-manual-creation checklist steps for the user."""
    r = await db.get(PageCreationRequest, request_id)
    if r is None or r.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Creation request not found")
    body = await req.json() if (req.headers.get("content-length") or "0") != "0" else {}
    step = (body.get("step") or "").strip()
    if not step or len(step) > 120:
        raise HTTPException(status_code=422, detail="step required (max 120 chars)")
    steps = list(r.manual_steps_completed or [])
    if step not in steps:
        steps.append(step)
    r.manual_steps_completed = steps
    await db.flush()
    return _serialize(r)


@router.post("/requests/{request_id}/link-page")
async def link_created_page(
    request_id: uuid.UUID,
    req: Request,
    ctx=Depends(require_permission(Permission.PAGE_CONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """After the user created the Page manually + ran OAuth re-connection,
    link the real connected Page to this creation request."""
    r = await db.get(PageCreationRequest, request_id)
    if r is None or r.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Creation request not found")
    body = await req.json()
    connected_id = body.get("connected_page_id")
    try:
        page_uuid = uuid.UUID(connected_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="connected_page_id required")
    page = await db.get(SocialPage, page_uuid)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not connected for this organization")
    r.connected_page_id = page.id
    r.status = PageCreationStatus.CONNECTED
    await db.flush()
    await record_audit(
        db, "page_factory.request_connected", "page_creation_request",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(r.id),
        context={"connected_page_id": str(page.id)},
    )
    return _serialize(r)


@router.post("/requests/{request_id}/attempt-api-create")
async def attempt_api_create(
    request_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_CONNECT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Opt-in: try the (rarely available) Graph Page creation endpoint.

    Never fabricates success: only a real Graph response marks the outcome.
    Standard apps receive an eligibility failure, recorded transparently.
    """
    if not (settings.META_APP_ID and settings.META_APP_SECRET):
        raise HTTPException(status_code=503, detail="Meta integration not configured")
    r = await db.get(PageCreationRequest, request_id)
    if r is None or r.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Creation request not found")

    # Find the connected user account token for this org
    from app.social_accounts.models import OAuthToken, SocialAccount
    from sqlalchemy import select as _sel

    account = (
        await db.execute(
            _sel(SocialAccount).where(
                SocialAccount.organization_id == ctx.organization.id,
                SocialAccount.status == AccountStatus.ACTIVE,
            )
        )
    ).scalars().first()
    if account is None:
        raise HTTPException(status_code=409, detail="Connect a Facebook account first")
    token_row = (
        await db.execute(
            _sel(OAuthToken)
            .where(OAuthToken.social_account_id == account.id)
            .order_by(OAuthToken.created_at.desc())
        )
    ).scalars().first()
    if token_row is None:
        raise HTTPException(status_code=409, detail="Account token missing; reconnect")
    from app.core import security as _sec

    token = _sec.decrypt_secret(token_row.encrypted_token)

    params: dict = {
        "name": r.page_name,
        "category_enum": r.category,
        "about": (r.about or r.description or ""),
        "picture": None,
        "cover_photo": None,
    }
    del params["picture"], params["cover_photo"]
    if r.website:
        params["website"] = r.website
    r.api_attempt_at = datetime.now(UTC)
    try:
        async with GraphClient(token) as client:
            body = await client.post(f"{account.external_user_id}/accounts", data=params)
        new_page_id = str(body.get("id", ""))
        r.status = PageCreationStatus.CREATED_MANUALLY
        r.api_attempt_error = {"result": "created", "graph_page_id": new_page_id}
        await db.flush()
        # refresh pages via re-discovery (a separate OAuth/user flow refreshes tokens)
        return {"created": True, "graph_page_id": new_page_id}
    except MetaError as exc:
        r.status = PageCreationStatus.API_REJECTED
        r.api_attempt_error = {
            "code": exc.code,
            "subcode": getattr(exc, "subcode", None),
            "message": str(exc)[:400],
        }
        await db.flush()
        await record_audit(
            db, "page_factory.api_attempt_failed", "page_creation_request",
            actor_user_id=ctx.user.id,
            organization_id=ctx.organization.id,
            resource_id=str(r.id),
            context={"code": exc.code},
        )
        return {
            "created": False,
            "reason": "Meta rejected the page creation request (typical for apps without Page-creation allowlisting)",
            "meta_code": exc.code,
            "detail": str(exc)[:400],
            "manual_creation_url": FB_CREATE_URL,
        }


# --- Page branding and strategy (applies to CONNECTED pages) ----------------

@router.post("/pages/{page_id}/brand")
async def set_brand_profile(
    page_id: uuid.UUID,
    req: Request,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    body = await req.json()

    def _clean(v, max_len=2000):
        return (str(v)[:max_len] if v is not None else None)

    brand = {
        "colors": body.get("colors") if isinstance(body.get("colors"), dict) else None,
        "logo_asset_id": _clean(body.get("logo_asset_id"), 64),
        "tone": _clean(body.get("tone"), 120),
        "mission": _clean(body.get("mission")),
        "value_prop": _clean(body.get("value_prop")),
        "tagline": _clean(body.get("tagline"), 200),
        "audience_description": _clean(body.get("audience_description"), 1000),
        "verified_facts": body.get("verified_facts") if isinstance(body.get("verified_facts"), dict) else {},
    }
    page.brand_profile = brand
    if body.get("timezone"):
        page.timezone = _clean(body.get("timezone"), 64)
    await db.flush()
    await record_audit(
        db, "page.brand_updated", "social_page",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(page.id),
    )
    return {"id": str(page.id), "brand_profile": brand}


@router.post("/pages/{page_id}/strategy")
async def set_content_strategy(
    page_id: uuid.UUID,
    body: StrategyBody,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    from sqlalchemy import select as _sel

    from app.page_factory.models import PageCreationRequest as _PCR  # linkage reuse

    strategy = {
        "pillars": body.pillars,
        "tone": body.tone,
        "target_audience": body.target_audience,
        "posting_frequency": body.posting_frequency,
        "languages": body.languages or [],
        "welcome_post_brief": body.welcome_post_brief,
    }
    page.content_strategy = strategy
    await db.flush()
    await record_audit(
        db, "page.strategy_updated", "social_page",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(page.id),
        context={"pillars": len(strategy["pillars"])},
    )
    return {"id": str(page.id), "content_strategy": strategy}
