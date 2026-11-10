"""M10 Telegram bot tests: linking, allowlist, authenticated status, webhook secret."""

import uuid

import pytest

PASSWORD = "Sup3rSecret123"
TG_WEBHOOK_SECRET = "tg-webhook-secret-123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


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
    org = (await client.post("/organizations", json={"name": "Sp Org"}, headers=headers)).json()
    headers["X-Organization-Id"] = org["id"]
    return headers, org["id"]


def _update(text: str, chat_id: int | None = None, user_id: int = 555222) -> dict:
    """chat ids are randomized: the test DB is shared across runs and bindings persist."""
    chat = chat_id if chat_id is not None else 9_000_000_000 + int(uuid.uuid4().hex[:8], 16) % 899_999_999
    return {
        "message": {
            "text": text,
            "chat": {"id": chat},
            "from": {"id": user_id, "username": "sp_tester", "first_name": "T"},
        }
    }


@pytest.fixture
def tg_settings(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "TELEGRAM_WEBHOOK_SECRET", TG_WEBHOOK_SECRET)
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(settings, "TELEGRAM_ALLOWED_USER_IDS", "")
    return settings


async def _post_update(client, body, secret: str | None = TG_WEBHOOK_SECRET):
    headers = {"X-Telegram-Bot-Api-Secret-Token": secret} if secret is not None else {}
    return await client.post("/integrations/webhooks/telegram", json=body, headers=headers)


async def test_webhook_requires_secret(client, tg_settings):
    res = await _post_update(client, _update("/status"), secret=None)
    assert res.status_code == 403
    res2 = await _post_update(client, _update("/status"), secret="wrong")
    assert res2.status_code == 403


async def test_unlinked_chat_rejected_helpfully(client, tg_settings):
    res = await _post_update(client, _update("/status"))
    assert res.status_code == 200
    assert res.json()["ok"] is True


async def test_link_code_flow_and_status(client, db_engine, tg_settings):
    headers, org_id = await _register_login_org(client, db_engine, f"user{uuid.uuid4().hex[:8]}@example.com")
    code_res = await client.post("/telegram/link-code", headers=headers)
    assert code_res.status_code == 200, code_res.text
    code = code_res.json()["code"]
    assert len(code) == 8

    from app.telegram.service import handle_update

    async with _session_factory(db_engine)() as sess:
        chat = 9_000_000_000 + int(uuid.uuid4().hex[:8], 16) % 899_999_999
        reply, binding = await handle_update(sess, _update(f"/start {code}", chat_id=chat))
        assert "Linked" in reply
        assert binding is not None
        await sess.commit()

        reply_status, binding2 = await handle_update(sess, _update("/status", chat_id=chat))
        assert "Sp Org" in reply_status
        assert "content pending approval" in reply_status
        await sess.commit()

        # the binding can then be revoked via API
        revoke = await client.delete(f"/telegram/bindings/{binding2.id}", headers=headers)
        assert revoke.status_code == 204


async def test_invalid_code_never_binds(client, db_engine, tg_settings):
    from app.telegram.service import handle_update

    chat = 9_000_000_000 + int(uuid.uuid4().hex[:8], 16) % 899_999_999
    async with _session_factory(db_engine)() as sess:
        reply, binding = await handle_update(sess, _update("/start DEADBEEF", chat_id=chat))
        assert binding is None
        assert "Invalid or expired code" in reply


async def test_used_code_cannot_be_reused(client, db_engine, tg_settings):
    headers, org_id = await _register_login_org(client, db_engine, f"reuse{uuid.uuid4().hex[:8]}@example.com")
    code = (await client.post("/telegram/link-code", headers=headers)).json()["code"]

    from app.telegram.service import handle_update

    async with _session_factory(db_engine)() as sess:
        chat_a = 9_000_000_000 + int(uuid.uuid4().hex[:8], 16) % 899_999_999
        chat_b = chat_a + 1
        first_reply, first_binding = await handle_update(sess, _update(f"/start {code}", chat_id=chat_a))
        assert first_binding is not None
        await sess.commit()
        second_reply, second_binding = await handle_update(
            sess, _update(f"/start {code}", chat_id=chat_b)
        )
        assert second_binding is None
        assert "Invalid or expired code" in second_reply


async def test_allowlist_blocks_linking(client, db_engine, tg_settings, monkeypatch):
    from app.telegram.service import handle_update

    monkeypatch.setattr(tg_settings, "TELEGRAM_ALLOWED_USER_IDS", "111222333")
    chat = 9_000_000_000 + int(uuid.uuid4().hex[:8], 16) % 899_999_999
    async with _session_factory(db_engine)() as sess:
        update_payload = {
            "message": {
                "text": "/start WHYNOT",
                "chat": {"id": chat},
                "from": {"id": 999, "username": "outsider", "first_name": "O"},
            }
        }
        reply, binding = await handle_update(sess, update_payload)
        assert binding is None
        assert "allowlist" in reply.lower()


async def test_link_code_endpoint_requires_auth(client, tg_settings, monkeypatch):
    unauth = await client.post("/telegram/link-code")
    assert unauth.status_code == 401
