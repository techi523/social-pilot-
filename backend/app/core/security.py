"""Security primitives.

- Argon2id password hashing (argon2-cffi).
- JWT access/refresh tokens (PyJWT).
- AES-256-GCM authenticated encryption for OAuth tokens and other secrets.
"""

import base64
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

_password_hasher = PasswordHasher()  # argon2id with sane defaults

# Maximum lifetimes (fuzzable token material)
_TOKEN_MAGIC = b"sp0"


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool | None:
    """Return True/False; None means the stored hash is corrupt/malformed."""
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except (VerificationError, InvalidHashError, ValueError):
        return None


def _create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: dict | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires = now + expires_delta
    payload = {
        "sub": subject,
        "type": token_type,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "iss": settings.APP_NAME,
    }
    if extra_claims:
        payload |= extra_claims
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, expires


def create_access_token(
    user_id: str,
    org_id: str | None = None,
    role: str | None = None,
) -> tuple[str, datetime]:
    return _create_token(
        subject=user_id,
        token_type="access",
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        extra_claims={"org": org_id, "role": role},
    )


def create_refresh_token(user_id: str) -> tuple[str, datetime]:
    return _create_token(
        subject=user_id,
        token_type="refresh",
        expires_delta=timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )


def decode_token(token: str, expected_type: str) -> dict:
    """Decode and validate a JWT. Raises jwt.PyJWTError on any problem."""
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["sub", "type", "exp"]},
        issuer=settings.APP_NAME,
    )
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError(f"expected {expected_type} token")
    return payload


def jwt_secret_fingerprint() -> str:
    """First 12 hex chars of the SHA-256 of the JWT secret for diagnostics."""
    import hashlib

    return hashlib.sha256(settings.JWT_SECRET_KEY.encode()).hexdigest()[:12]


# --- AES-256-GCM authenticated encryption for stored platform tokens ---

class EncryptionKeyError(RuntimeError):
    """Raised when token encryption is required but the key is not configured."""


def _get_aes_key() -> bytes:
    if not settings.ENCRYPTION_KEY:
        raise EncryptionKeyError(
            "ENCRYPTION_KEY is not configured; refusing to store platform credentials insecurely"
        )
    try:
        key = base64.urlsafe_b64decode(settings.ENCRYPTION_KEY)
    except Exception as exc:  # pragma: no cover - defensive
        raise EncryptionKeyError("ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise EncryptionKeyError("ENCRYPTION_KEY must decode to exactly 32 bytes")
    return key


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret with AES-256-GCM; output base64url(nonce|ciphertext)."""
    key = _get_aes_key()
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, plaintext.encode(), _TOKEN_MAGIC)
    return "v1:" + base64.urlsafe_b64encode(nonce + ct).decode()


def decrypt_secret(token: str) -> str:
    """Decrypt a value produced by encrypt_secret. Raises ValueError on tamper."""
    if not token.startswith("v1:"):
        raise ValueError("unrecognised secret envelope")
    key = _get_aes_key()
    raw = base64.urlsafe_b64decode(token[3:])
    nonce, ct = raw[:12], raw[12:]
    return AESGCM(key).decrypt(nonce, ct, _TOKEN_MAGIC).decode()
