"""Security primitive tests: password hashing, JWT lifecycle, AES-256-GCM."""

import base64
import os

import jwt as pyjwt
import pytest

from app.core import security


def test_password_hash_roundtrip():
    h = security.hash_password("Sup3rSecret!pass")
    assert h.startswith("$argon2")
    assert security.verify_password("Sup3rSecret!pass", h) is True
    assert security.verify_password("wrong", h) is False


def test_password_hash_corrupt_returns_none():
    assert security.verify_password("x", "$argon2id$v=19$m=65536,t=3,p=4") is None


def test_access_and_refresh_tokens():
    token, exp = security.create_access_token("user-123", org_id="org-1", role="owner")
    payload = security.decode_token(token, "access")
    assert payload["sub"] == "user-123"
    assert payload["org"] == "org-1"
    assert payload["role"] == "owner"
    assert payload["exp"] > payload["iat"]


def test_refresh_token_type_mismatch_rejected():
    refresh, _ = security.create_refresh_token("user-123")
    with pytest.raises(pyjwt.InvalidTokenError):
        security.decode_token(refresh, "access")


def test_tampered_token_rejected():
    token, _ = security.create_access_token("user-123")
    forged = token[:-4] + "AAAA"
    with pytest.raises(pyjwt.PyJWTError):
        security.decode_token(forged, "access")


def test_expired_token_rejected():
    import time

    token, _ = security.create_access_token("u")
    time.sleep(0.01)
    # not expired in this test (30 min default) - explicitly create an expired one
    expired_jwt = pyjwt.encode(
        {"sub": "u", "type": "access", "exp": 1, "iss": "SocialPilot AI"},
        security.settings.JWT_SECRET_KEY,
        algorithm=security.settings.JWT_ALGORITHM,
    )
    with pytest.raises(pyjwt.ExpiredSignatureError):
        security.decode_token(expired_jwt, "access")


@pytest.fixture
def encryption_key(monkeypatch):
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    monkeypatch.setattr("app.core.security.settings.ENCRYPTION_KEY", key)
    # module-level settings is the same object
    from app.core.config import settings as s

    monkeypatch.setattr(s, "ENCRYPTION_KEY", key)
    return key


def test_encrypt_decrypt_roundtrip(encryption_key):
    secret = "EAAx-meta-page-token-12345"
    envelope = security.encrypt_secret(secret)
    assert envelope.startswith("v1:")
    assert secret not in envelope
    assert security.decrypt_secret(envelope) == secret


def test_decrypt_rejects_tamper(encryption_key):
    envelope = security.encrypt_secret("hello")
    raw = base64.urlsafe_b64decode(envelope[3:])
    tampered = envelope[:3] + base64.urlsafe_b64encode(bytes([raw[0] ^ 0xFF]) + raw[1:]).decode()
    with pytest.raises(Exception):
        security.decrypt_secret(tampered)


def test_encrypt_without_key_raises(monkeypatch):
    from app.core.config import settings as s

    monkeypatch.setattr(s, "ENCRYPTION_KEY", "")
    with pytest.raises(security.EncryptionKeyError):
        security.encrypt_secret("token")
