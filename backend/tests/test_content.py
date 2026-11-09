"""AI content engine tests: provider independence, QC rules, media storage."""

import io
import uuid

import pytest

from app.ai import quality
from app.ai.interfaces import (
    CLASSIFICATION_CATEGORIES,
    TextProvider,
)
from app.ai.registry import get_registry
from app.media.storage import LocalStorage, MediaStorageError

PASSWORD = "Sup3rSecret123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _user_org(client, db_engine, unique_email):
    reg = await client.post("/auth/register", json={"email": unique_email, "password": PASSWORD, "full_name": "T"})
    assert reg.status_code == 201
    async with _session_factory(db_engine)() as s:
        from sqlalchemy import update
        from app.db.registry import User

        await s.execute(update(User).where(User.email == unique_email).values(is_verified=True))
        await s.commit()
    login = await client.post("/auth/login", json={"email": unique_email, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    org = (await client.post("/organizations", json={"name": "Org"}, headers=headers)).json()
    headers["X-Organization-Id"] = org["id"]
    return headers, org


def _fake_text_response(text: str) -> dict:
    return {"text": text, "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


class FakeTextProvider(TextProvider):
    provider_name = "fake"
    model_name = "fake-model"

    def __init__(self, text: str = '{"caption": "Hello world from fake provider", "hashtags": ["shop", "local"], "rationale": "r"}'):
        self.text = text

    async def generate_text(self, system_prompt: str, user_prompt: str) -> dict:
        return _fake_text_response(self.text)


def _force_registry(provider):
    registry = get_registry()
    get_registry.cache_clear() if False else None
    fresh = get_registry.__wrapped__()
    fresh._text = provider
    fresh._built = True
    return fresh


@pytest.fixture(autouse=True)
def _reset_ai_registry(monkeypatch):
    registry = get_registry()
    original = (registry._text, registry._built)
    yield registry
    registry._text, registry._built = original


async def test_generate_without_provider_returns_503(client, db_engine, unique_email, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_PROVIDER", None)
    monkeypatch.setattr(settings, "AI_API_KEY", "")

    registry = get_registry()
    registry._text = None
    registry._built = True

    headers, org = await _user_org(client, db_engine, unique_email)
    res = await client.post(
        "/content/generate",
        json={"topic": "New store opening", "tone": "friendly"},
        headers=headers,
    )
    assert res.status_code == 503
    assert "AI_PROVIDER" in res.json()["detail"]


async def test_generate_with_fake_provider_persists_content(client, db_engine, unique_email, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "AI_API_KEY", "fake-key")

    registry = get_registry()
    registry._text = FakeTextProvider()
    registry._built = True

    headers, org = await _user_org(client, db_engine, unique_email)
    res = await client.post(
        "/content/generate",
        json={"topic": "Weekly specials announce", "tone": "friendly"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "draft"
    assert data["hashtags"] == ["shop", "local"]
    assert data["qc"]["ok"] is True

    listing = await client.get("/content", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] >= 1

    content_id = data["content_id"]
    detail = await client.get(f"/content/{content_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["kind"] == "post"


async def test_duplicate_post_detected_by_hash(client, db_engine, unique_email):
    registry = get_registry()
    previous = (registry._text, registry._built)
    registry._text = FakeTextProvider()
    registry._built = True
    try:
        headers, org = await _user_org(client, db_engine, unique_email)
        body = {"topic": "Duplicate detection test", "tone": "neutral"}
        first = await client.post("/content/generate", json=body, headers=headers)
        assert first.status_code == 200
        second = await client.post("/content/generate", json=body, headers=headers)
        assert second.status_code == 200
        assert second.json()["qc"]["duplicate"] is True
        assert second.json()["qc"]["ok"] is False
    finally:
        registry._text, registry._built = previous


def test_qc_rule_engine_catches_issues():
    qc = quality.quality_check("Buy followers now and get 100% guaranteed engagement!", [], existing_hashes=set())
    assert qc["ok"] is False
    assert any(i.startswith("prohibited:") for i in qc["issues"])

    qc_placeholder = quality.quality_check(
        "Visit us at <<address here>> soon!", [], brief={"verified_facts": {}}, existing_hashes=set()
    )
    assert "placeholder_text" in qc_placeholder["warnings"]

    qc_shortener = quality.quality_check("Check https://bit.ly/3xY", [], existing_hashes=set())
    assert any("shortener" in i for i in qc_shortener["issues"])

    qc_https = quality.quality_check("Visit http://example.com now", [], existing_hashes=set())
    assert "link:not_https" in qc_https["warnings"]

    qc_tags = quality.quality_check("nice", ["#a"] * 35, existing_hashes=set())
    assert "hashtags_over_platform_limit" in qc_tags["issues"]


async def test_media_upload_roundtrip(client, db_engine, unique_email, tmp_path, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOCAL_MEDIA_DIR", str(tmp_path / "media"))
    headers, org = await _user_org(client, db_engine, unique_email)
    png_header = b"\x89PNG\r\n\x1a\n"
    payload = png_header + b"\x00" * 64
    res = await client.post(
        "/media/upload",
        files={"file": ("abus.png", io.BytesIO(payload), "image/png")},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    asset = res.json()
    assert asset["kind"] == "uploaded"
    assert asset["storage_key"].endswith(".png")

    listing = await client.get("/media", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] >= 1

    served = await client.get(asset["url"], headers=headers)
    assert served.status_code == 200
    assert served.content == payload
    assert served.headers["content-type"].startswith("image/png")


async def test_media_upload_rejects_non_image(client, db_engine, unique_email):
    headers, org = await _user_org(client, db_engine, unique_email)
    res = await client.post(
        "/media/upload",
        files={"file": ("x.exe", io.BytesIO(b"{}"), "application/octet-stream")},
        headers=headers,
    )
    assert res.status_code == 415


async def test_local_storage_rejects_path_traversal(tmp_path):
    storage = LocalStorage(root=str(tmp_path))
    with pytest.raises(MediaStorageError):
        await storage.open("../secret.png", uuid.uuid4())


async def test_classifier_outputs_valid_category():
    from app.ai.providers import OpenAICompatibleCommentClassifier

    class _TP(FakeTextProvider):
        async def generate_text(self, system_prompt, user_prompt):
            return _fake_text_response(
                '{"category": "product_enquiry", "confidence": 0.9, "reasoning": "asks about stock"}'
            )

    cl = OpenAICompatibleCommentClassifier(_TP())
    result = await cl.classify("Do you have this in blue size M?", context="")
    assert result.category in CLASSIFICATION_CATEGORIES
    assert result.category == "product_enquiry"
    assert result.confidence == pytest.approx(0.9)


async def test_image_generation_without_creds_returns_503(client, db_engine, unique_email, monkeypatch):
    from app.core.config import settings
    from app.media.image_service import ImageNotConfigured, image_status

    monkeypatch.setattr(settings, "IMAGE_PROVIDER", None)
    monkeypatch.setattr(settings, "IMAGE_API_KEY", "")
    assert image_status()["image_provider_configured"] is False

    from app.media import image_service

    with pytest.raises(ImageNotConfigured):
        await image_service.generate_and_store(
            None, organization_id=uuid.uuid4(), user_id=None, page_id=None, prompt="test"
        )
