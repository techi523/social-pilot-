"""Authentication service: registration, login, verification, resets.

Token handling rules:
- Opaque capability tokens are issued, hashed (sha256) at rest; never stored plaintext.
- Refresh tokens are validated against: JWT signature, expiry, redis
  blacklist (logout), and user active state.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt as pyjwt
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import settings
from app.core.logging import get_logger
from app.organizations.models import EmailToken, EmailTokenPurpose
from app.users.models import User
from app.notifications import email as email_svc

log = get_logger(__name__)

LOGIN_REQUIRED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password"
)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _redis():
    import redis.asyncio as aioredis

    from app.core.config import settings as s

    return aioredis.from_url(s.REDIS_URL)


async def blacklist_refresh(jti: str, remaining_seconds: int) -> None:
    r = _redis()
    try:
        await r.set(f"bl:{jti}", "1", ex=max(remaining_seconds, 60))
    finally:
        await r.aclose()


async def register_user(
    db: AsyncSession, *, email: str, password: str, full_name: str
) -> User:
    email = email.strip().lower()
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )
    user = User(
        email=email,
        hashed_password=security.hash_password(password),
        full_name=full_name.strip(),
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    await db.flush()
    return user


async def issue_email_verification(db: AsyncSession, user: User) -> str:
    """Create a verification token and send the email. Returns token link."""
    await db.execute(
        update(EmailToken)
        .where(
            EmailToken.user_id == user.id,
            EmailToken.purpose == EmailTokenPurpose.EMAIL_VERIFY,
            EmailToken.used_at.is_(None),
        )
        .values(used_at=datetime.now(UTC))
    )
    token = secrets.token_urlsafe(32)
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=EmailTokenPurpose.EMAIL_VERIFY,
            token_hash=_hash_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
    )
    await db.flush()
    subject, body = email_svc.verification_email(
        f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={token}"
    )
    await email_svc.send_email(user.email, subject, body)
    return token


async def verify_email_token(db: AsyncSession, token: str) -> User:
    res = await db.execute(
        select(EmailToken).where(
            EmailToken.token_hash == _hash_token(token),
            EmailToken.purpose == EmailTokenPurpose.EMAIL_VERIFY,
            EmailToken.used_at.is_(None),
        )
    )
    record = res.scalar_one_or_none()
    if record is None or record.expires_at < datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    record.used_at = datetime.now(UTC)
    user = await db.get(User, record.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid verification link")
    user.is_verified = True
    await db.flush()
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    res = await db.execute(select(User).where(User.email == email.strip().lower()))
    user = res.scalar_one_or_none()
    if user is None:
        # Consume hash time to reduce user-enumeration timing signal
        security.hash_password(password)
        raise LOGIN_REQUIRED
    result = security.verify_password(password, user.hashed_password)
    if result is False:
        raise LOGIN_REQUIRED
    if result is None:
        # corrupt hash; treat as failed auth
        raise LOGIN_REQUIRED
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account deactivated")
    if not user.is_verified:
        raise HTTPException(
            status_code=403,
            detail="Email not verified. Check your inbox for the verification link.",
        )
    user.last_login_at = datetime.now(UTC)
    return user


async def issue_password_reset(db: AsyncSession, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        EmailToken(
            user_id=user.id,
            purpose=EmailTokenPurpose.PASSWORD_RESET,
            token_hash=_hash_token(token),
            expires_at=datetime.now(UTC) + timedelta(hours=2),
        )
    )
    await db.flush()
    subject, body = email_svc.password_reset_email(
        f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={token}"
    )
    await email_svc.send_email(user.email, subject, body)
    return token


async def reset_password(db: AsyncSession, token: str, new_password: str) -> User:
    res = await db.execute(
        select(EmailToken).where(
            EmailToken.token_hash == _hash_token(token),
            EmailToken.purpose == EmailTokenPurpose.PASSWORD_RESET,
            EmailToken.used_at.is_(None),
        )
    )
    record = res.scalar_one_or_none()
    if record is None or record.expires_at < datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Invalid or expired reset link")
    record.used_at = datetime.now(UTC)
    user = await db.get(User, record.user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="Invalid reset link")
    user.hashed_password = security.hash_password(new_password)
    await db.flush()
    return user
