"""Auth endpoints: /api/v1/auth/*"""

from datetime import UTC, datetime
from uuid import UUID

import jwt as pyjwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.dependencies import get_current_user
from app.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MeResponse,
    MembershipOut,
    AuthUserOut,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenPair,
    VerifyEmailRequest,
)
from app.core import security
from app.core.db import get_db
from app.core.rate_limit import enforce_rate_limit
from app.organizations.models import Membership, Organization
from app.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="register", limit=10, window_seconds=300)
    user = await service.register_user(
        db, email=body.email, password=body.password, full_name=body.full_name
    )
    await service.issue_email_verification(db, user)
    return {"id": str(user.id), "email": user.email, "verification_required": True}


@router.post("/verify-email")
async def verify_email(
    body: VerifyEmailRequest, request: Request, db: AsyncSession = Depends(get_db)
) -> dict:
    await enforce_rate_limit(request, bucket="verify-email", limit=10, window_seconds=300)
    await service.verify_email_token(db, body.token)
    return {"verified": True}


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(
    body: ResendVerificationRequest, request: Request, db: AsyncSession = Depends(get_db)
) -> dict:
    await enforce_rate_limit(request, bucket="resend-verification", limit=5, window_seconds=600)
    res = await db.execute(select(User).where(User.email == body.email.lower()))
    user = res.scalar_one_or_none()
    # Always 202: do not reveal whether the account exists
    if user and not user.is_verified and user.is_active:
        await service.issue_email_verification(db, user)
    return {"status": "accepted"}


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    body: ForgotPasswordRequest, request: Request, db: AsyncSession = Depends(get_db)
) -> dict:
    await enforce_rate_limit(request, bucket="forgot-password", limit=5, window_seconds=600)
    res = await db.execute(select(User).where(User.email == body.email.lower()))
    user = res.scalar_one_or_none()
    if user and user.is_active:
        await service.issue_password_reset(db, user)
    # Always 202 (enumeration-safe)
    return {"status": "accepted"}


@router.post("/reset-password")
async def reset_password(
    body: ResetPasswordRequest, request: Request, db: AsyncSession = Depends(get_db)
) -> dict:
    await enforce_rate_limit(request, bucket="reset-password", limit=10, window_seconds=300)
    await service.reset_password(db, body.token, body.new_password)
    return {"reset": True}


@router.post("/login", response_model=TokenPair)
async def login(
    body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)
) -> TokenPair:
    await enforce_rate_limit(request, bucket="login", limit=20, window_seconds=300)
    user = await service.authenticate(db, body.email, body.password)
    access, _ = security.create_access_token(str(user.id))
    refresh, _ = security.create_refresh_token(str(user.id))
    return TokenPair(access_token=access, refresh_token=refresh)


@router.post("/refresh", response_model=TokenPair)
async def refresh(
    body: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenPair:
    await enforce_rate_limit(request, bucket="refresh", limit=60, window_seconds=60)
    try:
        payload = security.decode_token(body.refresh_token, "refresh")
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except pyjwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    jti = payload.get("jti", "")
    r = None
    # Blacklist check: logged-out refresh tokens must die instantly.
    import redis.asyncio as aioredis

    from app.core.config import settings as s

    r = aioredis.from_url(s.REDIS_URL)
    try:
        blacklisted = await r.get(f"bl:{jti}")
    finally:
        await r.aclose()
    if blacklisted:
        raise HTTPException(status_code=401, detail="Refresh token revoked")

    user = await db.get(User, UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User inactive")

    access, _ = security.create_access_token(str(user.id))
    new_refresh, _ = security.create_refresh_token(str(user.id))
    return TokenPair(access_token=access, refresh_token=new_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, user: User = Depends(get_current_user)) -> None:
    try:
        payload = security.decode_token(body.refresh_token, "refresh")
    except pyjwt.PyJWTError:
        return
    exp = payload.get("exp", 0)
    remaining = int(exp - datetime.now(UTC).timestamp())
    await service.blacklist_refresh(payload.get("jti", ""), remaining)


@router.get("/me", response_model=MeResponse)
async def me(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> MeResponse:
    res = await db.execute(
        select(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user.id, Membership.is_active.is_(True))
    )
    rows = res.all()
    ms = [
        MembershipOut(
            organization_id=org.id,
            organization_name=org.name,
            role=m.role,  # type: ignore[arg-type]
            is_active=m.is_active,
        )
        for m, org in rows
    ]
    return MeResponse(user=AuthUserOut.model_validate(user), memberships=ms)
