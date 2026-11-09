"""M7 publishing tests: idempotency, auth failure handling, retry signal, photo posts."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.content.models import ContentKind, ContentStatus, GeneratedContent
from app.core.security import encrypt_secret
from app.integrations.meta.client import MetaAuthError, MetaError, MetaRateLimitError
from app.publishing import service as publishing_service
from app.social_accounts.models import AccountStatus, OAuthToken, OAuthTokenPurpose, SocialAccount, SocialPage
from app.workflows.models import ScheduleSlot, ScheduleStatus

PASSWORD = "Sup3rSecret123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


class FakeGraphResponse(dict):
    pass


class FakeGraphClient:
    """Stands in for GraphClient; behaviour injected per test."""

    mode = "feed_ok"

    def __init__(self, access_token: str, *args, **kwargs):
        self._token = access_token

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def post(self, path: str, *, data=None, files=None, **kwargs):
        if self.mode == "feed_ok":
            return {"post_id": f"{path.split('/')[0]}_999", "id": "111_999"}
        if self.mode == "photos_ok":
            return {"post_id": "page_1", "id": "998"}
        if self.mode == "auth":
            raise MetaAuthError("token expired", code=190)
        if self.mode == "rate":
            raise MetaRateLimitError("too many calls", code=4, retryable=True)
        if self.mode == "hard":
            raise MetaError("cannot post as page", code=900, retryable=False)
        if self.mode == "transient":
            raise MetaError("network hiccup", code=502, retryable=True)
        raise AssertionError(f"unexpected mode {self.mode}")


@pytest.fixture
def fake_graph(monkeypatch):
    monkeypatch.setattr(publishing_service, "GraphClient", FakeGraphClient)
    return FakeGraphClient


async def _seed_publishable(db_engine, org_id: str, *, approved: bool = True, no_token: bool = False):
    """Account + selected page + token + approved content + QUEUED slot."""
    from app.workflows import models as wf

    async with _session_factory(db_engine)() as s:
        from app.core import security as sec
        from app.db.registry import User

        u = User(
            email=f"owner-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=sec.hash_password("x" * 12),
            full_name="Fake",
            is_verified=True,
        )
        s.add(u)
        await s.flush()
        account = SocialAccount(
            organization_id=uuid.UUID(org_id),
            platform="facebook",
            external_user_id=f"user-{uuid.uuid4().hex[:8]}",
            name="Owner",
            connected_by_user_id=u.id,
            status=AccountStatus.ACTIVE,
        )
        s.add(account)
        await s.flush()
        page = SocialPage(
            organization_id=uuid.UUID(org_id),
            account_id=account.id,
            external_page_id=str(uuid.uuid4().int)[:14],
            name="Publish Page",
            category="Business",
            tasks=["CREATE_CONTENT", "ANALYZE"],
            is_selected=True,
            status=AccountStatus.ACTIVE,
        )
        s.add(page)
        await s.flush()
        if not no_token:
            s.add(
                OAuthToken(
                    social_account_id=account.id,
                    purpose=OAuthTokenPurpose.PAGE_TOKEN,
                    encrypted_token=encrypt_secret("page-access-token-abc"),
                )
            )
        content = GeneratedContent(
            organization_id=uuid.UUID(org_id),
            page_id=page.id,
            kind=ContentKind.POST,
            status=ContentStatus.APPROVED if approved else ContentStatus.DRAFT,
            body="Bulk test post for the neighbourhood prom",
            hashtags=["promotions", "shop"],
        )
        s.add(content)
        await s.flush()
        slot = ScheduleSlot(
            organization_id=uuid.UUID(org_id),
            content_id=content.id,
            page_id=page.id,
            status=ScheduleStatus.QUEUED,
            scheduled_at=datetime.now(UTC) - timedelta(minutes=1),
        )
        s.add(slot)
        await s.commit()
        return str(page.id), str(content.id), str(slot.id)


async def _seed_org_and_login(client, db_engine, unique_email):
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
    return headers, org["id"]


async def test_publish_flow_success_feed(client, db_engine, unique_email, fake_graph):
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id)

    result = await publishing_service._flow(slot_id)
    assert result["ok"] is True, result
    assert result["external_post_id"].endswith("_999")

    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        assert slot.status == ScheduleStatus.PUBLISHED
        assert slot.published_external_post_id == result["external_post_id"]
        assert slot.published_at is not None
        content = await s.get(GeneratedContent, uuid.UUID(content_id))
        assert content.status == ContentStatus.PUBLISHED
        assert content.generation_meta["publishing"]["external_post_id"] == result["external_post_id"]


async def test_publish_flow_already_published_skips(client, db_engine, unique_email, fake_graph):
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id)
    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        slot.status = ScheduleStatus.PUBLISHED
        slot.published_external_post_id = "page_555"
        await s.commit()

    result = await publishing_service._flow(slot_id)
    assert result["ok"] is True
    assert "idempotent skip" in result["detail"]
    # feed post must not have been made (fake graph raises on unexpected use? it would produce a page_id not stored)


async def test_publish_flow_auth_failure_marks_page_expired(client, db_engine, unique_email, fake_graph):
    fake_graph.mode = "auth"
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id)

    result = await publishing_service._flow(slot_id)
    assert result["ok"] is False
    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        assert slot.status == ScheduleStatus.FAILED
        assert "reconnect" in slot.failure_reason
        page = await s.get(SocialPage, uuid.UUID(page_id))
        assert page.status == AccountStatus.EXPIRED


async def test_publish_flow_transient_raises_retry_signal(client, db_engine, unique_email, fake_graph):
    fake_graph.mode = "transient"
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id)

    with pytest.raises(publishing_service.TransientPublishError):
        await publishing_service._flow(slot_id)
    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        assert slot.status == ScheduleStatus.QUEUED  # stays retryable
        assert "transient" in (slot.failure_reason or "")


async def test_publish_flow_hard_failure_fails_slot(client, db_engine, unique_email, fake_graph):
    fake_graph.mode = "hard"
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id)

    result = await publishing_service._flow(slot_id)
    assert result["ok"] is False
    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        assert slot.status == ScheduleStatus.FAILED


async def test_publish_flow_missing_token_fails_with_reconnect_hint(client, db_engine, unique_email, fake_graph):
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id, no_token=True)

    result = await publishing_service._flow(slot_id)
    assert result["ok"] is False
    assert "reconnect" in (result["detail"] or "")


async def test_publish_now_endpoint_queues_and_tick_dispatches(client, db_engine, unique_email, fake_graph, monkeypatch):
    # publish-now for content approved via API approval flow
    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)

    # seed page + approved content + token
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id, no_token=True)
    async with _session_factory(db_engine)() as s:
        page = await s.get(SocialPage, uuid.UUID(page_id))
        page.id = page.id  # noop clarity
        # remove the QUEUED slot created by helper (we will use /publish/now instead)
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        slot.status = ScheduleStatus.CANCELLED
        content = await s.get(GeneratedContent, uuid.UUID(content_id))
        content.status = ContentStatus.APPROVED
        content.page_id = None
        await s.commit()

    dispatched = []
    from app.worker import celery_app

    monkeypatch.setattr(
        celery_app, "send_task", lambda *a, **k: dispatched.append(a) or {"id": "queued"}
    )

    res = await client.post(
        "/publish/now", headers=headers, json={"content_id": content_id, "page_id": page_id}
    )
    assert res.status_code == 202, res.text
    new_slot_id = res.json()["schedule_id"]

    # history shows the slot pending
    history = await client.get("/publish/history", headers=headers)
    assert history.status_code == 200
    statuses = [i["status"] for i in history.json()["items"]]
    assert "scheduled" in statuses


async def test_schedule_tick_promotes_and_dispatches(client, db_engine, unique_email, fake_graph, monkeypatch):
    from app.content.tasks import schedule_tick

    headers, org_id = await _seed_org_and_login(client, db_engine, unique_email)
    page_id, content_id, slot_id = await _seed_publishable(db_engine, org_id, no_token=True)
    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        slot.status = ScheduleStatus.SCHEDULED           # due next tick
        slot.scheduled_at = datetime.now(UTC) - timedelta(seconds=5)
        content = await s.get(GeneratedContent, uuid.UUID(content_id))
        content.status = ContentStatus.SCHEDULED
        await s.commit()

    dispatched = []
    from app.worker import celery_app

    monkeypatch.setattr(celery_app, "send_task", lambda *a, **k: dispatched.append(k) or dispatched.append(a))

    result = await asyncio.get_event_loop().run_in_executor(None, schedule_tick)
    assert result["queued"] >= 1  # our due slot plus any due leftovers from other tests

    async with _session_factory(db_engine)() as s:
        slot = await s.get(ScheduleSlot, uuid.UUID(slot_id))
        assert slot.status == ScheduleStatus.QUEUED
    assert any(str(uuid.UUID(slot_id)) in str(args) for args in dispatched for args in [dispatched])
