"""M8 community inbox tests: materialization, classification, human-approved replies."""

import uuid

import pytest
from sqlalchemy import select

from app.social_accounts.models import AccountStatus, OAuthToken, OAuthTokenPurpose, SocialAccount, SocialPage
from app.core.security import encrypt_secret

PASSWORD = "Sup3rSecret123"

WEBHOOK_SECRET = "whsec_test_secret"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


def _stub_registry_factory(classifier=None, replies=None):
    class _StubRegistry:
        def __init__(self):
            self.classifier = classifier
            self.replies = replies

    return _StubRegistry


def _patch_registry(monkeypatch, classifier=None, replies=None):
    stub = _stub_registry_factory(classifier=classifier, replies=replies)
    monkeypatch.setattr("app.community.service.get_registry", stub)
    monkeypatch.setattr("app.community.router.get_registry", stub)


async def _process():
    """Run the worker materialization coroutine in-process."""
    from app.community.tasks import _process_due

    return await _process_due()


async def _register_login_org(client, db_engine, unique_email):
    reg = await client.post("/auth/register", json={"email": unique_email, "password": PASSWORD, "full_name": "T"})
    assert reg.status_code == 201, reg.text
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


async def _seed_connectable_page(db_engine, org_id: str, external_page_id: str | None = None) -> str:
    """Connected account + page + page token; returns external page id."""
    external_page_id = external_page_id or str(uuid.uuid4().int)[:14]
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
            external_page_id=external_page_id,
            name="Community Page",
            category="Business",
            tasks=["CREATE_CONTENT", "ANALYZE", "MANAGE_COMMUNITY_MANAGEMENT"],
            is_selected=True,
            status=AccountStatus.ACTIVE,
        )
        s.add(page)
        await s.flush()
        s.add(
            OAuthToken(
                social_account_id=account.id,
                purpose=OAuthTokenPurpose.PAGE_TOKEN,
                encrypted_token=encrypt_secret("page-token-xyz"),
            )
        )
        await s.commit()
    return external_page_id


async def _store_webhook_events(client, db_engine, external_page_id: str, values: list[dict]):
    """Insert webhook events via the real authenticated webhook endpoint."""
    import hashlib
    import hmac
    import json

    from app.core.config import settings

    payload = {
        "object": "page",
        "entry": [
            {"id": external_page_id, "changes": [{"field": "feed", "value": v} for v in values]}
        ],
    }
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    previous = settings.META_WEBHOOK_APP_SECRET
    settings.META_WEBHOOK_APP_SECRET = WEBHOOK_SECRET
    try:
        res = await client.post(
            "/integrations/webhooks/meta",
            content=raw,
            headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"},
        )
    finally:
        settings.META_WEBHOOK_APP_SECRET = previous
    assert res.status_code == 200, res.text
    return res.json()


class _StubClassifier:
    provider_name = "stub"

    def __init__(self):
        self.sent = []

    async def classify(self, text: str, context: str = ""):
        self.sent.append(text)
        from app.ai.interfaces import Classification

        category = "sales_lead" if "buy two" in text.lower() else "general_question"
        return Classification(category=category, confidence=0.8, reasoning="test", meta={})


class _StubReplyGenerator:
    provider_name = "stub"
    model_name = "stub"

    async def generate_reply(
        self, *, comment_text, context, brand_profile, verified_facts, tone, conversation_history=None
    ):
        from app.ai.interfaces import GeneratedReply

        facts = ", ".join(sorted(verified_facts.keys())) or "none"
        return GeneratedReply(
            reply_text=f"Thanks for reaching out! ({facts}) hours: {verified_facts.get('opening_hours', 'contact us')}",
            confidence=0.9,
            meta={},
        )


class _StubGraphClient:
    """Replaces GraphClient in community router reply sending."""

    def __init__(self, access_token: str, *args, **kwargs):
        self._token = access_token

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def post(self, path: str, *, data=None, **kwargs):
        assert data and "message" in data
        return {"id": f"reply_{uuid.uuid4().hex[:8]}"}


async def test_webhook_events_become_inbox_conversations(client, db_engine, unique_email):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    external_page_id = await _seed_connectable_page(db_engine, org_id)
    await _store_webhook_events(
        client,
        db_engine,
        external_page_id,
        [
            {
                "item": "comment",
                "verb": "add",
                "comment_id": "cmt_1",
                "post_id": "post_9",
                "from": "123456789",
                "message": "Do you deliver on Sundays?",
            },
            {"item": "post", "verb": "add", "post_id": "post_88", "from": "", "message": "Our new store opens!"},
        ],
    )
    result = await _process()
    assert result["processed"] >= 2, result

    convs = await client.get("/inbox/conversations", headers=headers)
    assert convs.status_code == 200
    items = convs.json()["items"]
    assert len(items) >= 2
    thread_ids = [c["external_thread_id"] for c in items]
    assert "cmt_1" in thread_ids

    before = await client.get("/inbox/conversations", headers=headers)
    await _process()
    after = await client.get("/inbox/conversations", headers=headers)
    assert after.json()["total"] == before.json()["total"]


async def test_conversation_detail_and_classify_with_stub(client, db_engine, unique_email, monkeypatch):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    external_page_id = await _seed_connectable_page(db_engine, org_id)
    await _store_webhook_events(
        client,
        db_engine,
        external_page_id,
        [
            {
                "item": "comment",
                "verb": "add",
                "comment_id": "cmt_buy_99",
                "post_id": "post_7",
                "from": "cust_1",
                "message": "How much if I want to buy two of the big picnic basket? Also do you do delivery Sundays?",
            }
        ],
    )
    stub = _StubClassifier()
    _patch_registry(monkeypatch, classifier=stub)
    await _process()

    listing = await client.get("/inbox/conversations", headers=headers)
    conversation = listing.json()["items"][0]
    detail = await client.get(f"/inbox/conversations/{conversation['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    messages = detail.json()["messages"]
    incoming = [m for m in messages if m["direction"] == "incoming"]
    assert len(incoming) == 1
    classification = incoming[0]["classification"]
    assert classification["category"] == "sales_lead"
    assert classification["confidence"] == pytest.approx(0.8)
    assert any("buy two" in t for t in stub.sent)

    res = await client.post(f"/inbox/messages/{incoming[0]['id']}/classify", headers=headers)
    assert res.status_code == 200
    assert res.json()["classification"]["category"] in ("sales_lead", "general_question")


async def test_suggest_reply_records_verified_fact_usage_and_approval_flow(client, db_engine, unique_email, monkeypatch):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    external_page_id = await _seed_connectable_page(db_engine, org_id)
    await _store_webhook_events(
        client,
        db_engine,
        external_page_id,
        [
            {
                "item": "comment",
                "verb": "add",
                "comment_id": "cmt_hours",
                "post_id": "post_5",
                "from": "cust_9",
                "message": "What time do you open on Saturdays?",
            }
        ],
    )
    _patch_registry(monkeypatch, classifier=_StubClassifier(), replies=_StubReplyGenerator())
    await _process()

    listing = await client.get("/inbox/conversations", headers=headers)
    conversation = listing.json()["items"][0]
    detail = await client.get(f"/inbox/conversations/{conversation['id']}", headers=headers)
    incoming = [m for m in detail.json()["messages"] if m["direction"] == "incoming"][0]

    res = await client.post(
        f"/inbox/messages/{incoming['id']}/suggest-reply",
        headers=headers,
        json={"extra_verified_facts": {"opening_hours": "Sat 9am: 8"}},
    )
    res = await client.post(
        f"/inbox/messages/{incoming['id']}/suggest-reply",
        headers=headers,
        json={"extra_verified_facts": {"opening_hours": "Sat 9am-8pm"}},
    )
    assert res.status_code == 202, res.text
    suggestion = res.json()["reply_suggestion"]
    assert suggestion["content_id"]
    assert "opening_hours" in suggestion["text"]

    from app.db.registry import GeneratedContent

    async with _session_factory(db_engine)() as s:
        content = await s.get(GeneratedContent, uuid.UUID(suggestion["content_id"]))
        assert content.kind.value == "comment_reply"
        assert content.status.value == "pending_approval"

    approve = await client.post(
        f"/content/{suggestion['content_id']}/approve", headers=headers, json={"note": "Fine"}
    )
    assert approve.status_code == 409


async def test_send_reply_uses_page_token_and_marks_answered(client, db_engine, unique_email, monkeypatch):
    from app.community import router as community_router

    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    external_page_id = await _seed_connectable_page(db_engine, org_id)
    await _store_webhook_events(
        client,
        db_engine,
        external_page_id,
        [
            {
                "item": "comment",
                "verb": "add",
                "comment_id": "cmt_send",
                "post_id": "post_3",
                "from": "cust_77",
                "message": "Is the grey colour back in stock?",
            }
        ],
    )
    _patch_registry(monkeypatch, classifier=_StubClassifier(), replies=_StubReplyGenerator())
    await _process()

    monkeypatch.setattr(community_router, "GraphClient", _StubGraphClient)

    listing = await client.get("/inbox/conversations", headers=headers)
    conversation = listing.json()["items"][0]
    detail = await client.get(f"/inbox/conversations/{conversation['id']}", headers=headers)
    incoming = [m for m in detail.json()["messages"] if m["direction"] == "incoming"][0]

    res = await client.post(
        f"/inbox/messages/{incoming['id']}/reply",
        headers=headers,
        json={"text": "Yes it is - restocked Friday!"},
    )
    assert res.status_code == 202, res.text
    assert res.json()["external_reply_id"]

    detail2 = await client.get(f"/inbox/conversations/{conversation['id']}", headers=headers)
    outgoing = [m for m in detail2.json()["messages"] if m["direction"] == "outgoing"]
    assert len(outgoing) == 1
    assert outgoing[0]["message_text"] == "Yes it is - restocked Friday!"
    incoming2 = [m for m in detail2.json()["messages"] if m["direction"] == "incoming"][0]
    assert incoming2["needs_attention"] is False


async def test_faq_binding_upsert_requires_automation_permission(client, db_engine, unique_email):
    from tests.test_workflows import _add_member_with_role

    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    viewer = await _add_member_with_role(client, db_engine, headers, "viewer", "m8-faq@example.com")
    denied = await client.post(
        "/inbox/faq",
        headers=viewer,
        json={"conversation_category": "general_question", "mode": "human_approved"},
    )
    assert denied.status_code == 403

    allowed = await client.post(
        "/inbox/faq",
        headers=headers,
        json={
            "conversation_category": "general_question",
            "mode": "human_approved",
            "training_data": {"q": "opening hours?", "a": "9am-6pm weekdays"},
        },
    )
    assert allowed.status_code == 201, allowed.text

    again = await client.post(
        "/inbox/faq",
        headers=headers,
        json={"conversation_category": "general_question", "mode": "hidden"},
    )
    assert again.status_code == 201
    assert again.json()["mode"] == "hidden"

    listing = await client.get("/inbox/faq", headers=headers)
    assert listing.status_code == 200
    assert len(listing.json()["items"]) == 1  # upsert, not duplicate


async def test_inbox_assignment_and_moderation(client, db_engine, unique_email):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    external_page_id = await _seed_connectable_page(db_engine, org_id)
    await _store_webhook_events(
        client,
        db_engine,
        external_page_id,
        [{"item": "post", "verb": "add", "post_id": "post_mod", "from": "", "message": "Thread starter"}],
    )
    await _process()
    listing = await client.get("/inbox/conversations", headers=headers)
    conversation = listing.json()["items"][0]

    me = await client.get("/auth/me", headers=headers)
    user_id = me.json()["user"]["id"]
    res = await client.post(
        f"/inbox/conversations/{conversation['id']}/assign", headers=headers, json={"user_id": user_id}
    )
    assert res.status_code == 200, res.text
    assert res.json()["assigned_admin_id"] == user_id

    hide = await client.post(f"/inbox/conversations/{conversation['id']}/hide", headers=headers)
    assert hide.status_code == 200 and hide.json()["status"] == "hidden"
    listed_hidden = await client.get("/inbox/conversations?status=hidden", headers=headers)
    assert any(c["id"] == conversation["id"] for c in listed_hidden.json()["items"])

    restore = await client.post(f"/inbox/conversations/{conversation['id']}/restore", headers=headers)
    assert restore.json()["status"] == "open"

    delete = await client.delete(f"/inbox/conversations/{conversation['id']}", headers=headers)
    assert delete.status_code == 204
    after = await client.get(f"/inbox/conversations/{conversation['id']}", headers=headers)
    assert after.status_code == 404
