"""M6 workflow tests: campaigns, approvals state machine, scheduling."""

import uuid

from app.db.registry import ScheduleSlot
from app.workflows.models import ApprovalHistory, ScheduleStatus

PASSWORD = "Sup3rSecret123"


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
    org = (await client.post("/organizations", json={"name": "Org"}, headers=headers)).json()
    headers["X-Organization-Id"] = org["id"]
    return headers, org, unique_email


async def _add_member_with_role(client, db_engine, owner_headers, role: str, base_email: str):
    """Register a second user, owner adds them to org with the given role."""
    email = f"m{uuid.uuid4().hex[:8]}-{base_email}"
    reg = await client.post("/auth/register", json={"email": email, "password": PASSWORD, "full_name": "M"})
    assert reg.status_code == 201, reg.text
    async with _session_factory(db_engine)() as s:
        from sqlalchemy import update
        from app.db.registry import User

        await s.execute(update(User).where(User.email == email).values(is_verified=True))
        await s.commit()
    org_id = owner_headers["X-Organization-Id"]
    res = await client.post(
        f"/organizations/{org_id}/members", json={"email": email, "role": role}, headers=owner_headers
    )
    assert res.status_code == 201, res.text
    login = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
    return {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Organization-Id": org_id,
    }


async def _make_content(client, db_engine, headers, monkeypatch):
    """Generate a DRAFT post via the fake text provider."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "AI_API_KEY", "fake-key")
    from app.ai.registry import get_registry

    class _TP:
        provider_name = "fake"
        model_name = "fake-model"

        async def generate_text(self, system_prompt, user_prompt):
            return {
                "text": '{"caption": "This is a brand-safe test caption about our weekly product update.", "hashtags": ["shop"], "rationale": "ok"}',
                "usage": {"prompt_tokens": 5, "completion_tokens": 5},
            }

    registry = get_registry()
    registry._text = _TP()
    registry._built = True

    res = await client.post(
        "/content/generate",
        json={"topic": "product update announcement", "tone": "friendly"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()["content_id"]


async def test_campaign_crud_and_attach(client, db_engine, unique_email, monkeypatch):
    headers, org, _ = await _register_login_org(client, db_engine, unique_email)
    created = await client.post(
        "/campaigns",
        headers=headers,
        json={"name": "Spring promo", "objective": "reach", "metadata_json": {"keyword_bucket": "spring"}},
    )
    assert created.status_code == 201, created.text
    campaign = created.json()
    assert campaign["status"] == "planning"

    listing = await client.get("/campaigns", headers=headers)
    assert listing.status_code == 200 and listing.json()["total"] >= 1

    patched = await client.patch(f"/campaigns/{campaign['id']}", headers=headers, json={"status": "active"})
    assert patched.status_code == 200 and patched.json()["status"] == "active"

    bad = await client.patch(
        f"/campaigns/{campaign['id']}",
        headers=headers,
        json={"start_date": "2027-01-10T00:00:00Z", "end_date": "2027-01-01T00:00:00Z"},
    )
    assert bad.status_code == 422

    content_id = await _make_content(client, db_engine, headers, monkeypatch)
    attach = await client.post(
        f"/campaigns/{campaign['id']}/content", headers=headers, json={"content_ids": [content_id]}
    )
    assert attach.status_code == 200, attach.text

    detail = await client.get(f"/content/{content_id}", headers=headers)
    assert detail.json()["campaign_id"] == campaign["id"]


async def test_campaign_cross_org_hidden(client, db_engine, unique_email):
    headers, org, _ = await _register_login_org(client, db_engine, unique_email)
    created = await client.post("/campaigns", headers=headers, json={"name": "Secret spring promo"})
    campaign = created.json()
    other, _, _ = await _register_login_org(client, db_engine, f"other-{unique_email}")
    res = await client.get(f"/campaigns/{campaign['id']}", headers=other)
    assert res.status_code == 404


async def test_approval_state_machine_full_flow(client, db_engine, unique_email, monkeypatch):
    headers, org, base = await _register_login_org(client, db_engine, unique_email)
    approver = await _add_member_with_role(client, db_engine, headers, "approver", base)

    content_id = await _make_content(client, db_engine, headers, monkeypatch)

    # candidate cannot approve before submission
    early = await client.post(f"/content/{content_id}/approve", headers=approver)
    assert early.status_code == 409

    submit = await client.post(f"/content/{content_id}/submit", headers=headers)
    assert submit.status_code == 200, submit.text
    assert submit.json()["status"] == "pending_approval"

    # author cannot approve own work
    own = await client.post(f"/content/{content_id}/approve", headers=headers, json={"note": "ok"})
    assert own.status_code == 409
    assert own.json()["detail"] == "Self-approval is not allowed"

    # reviewer requests changes with reason
    changes = await client.post(
        f"/content/{content_id}/request-changes",
        headers=approver,
        json={"note": "Mention store hours please"},
    )
    assert changes.status_code == 200, changes.text
    assert changes.json()["status"] == "changes_requested"

    # empty rejection reason rejected with 422
    resubmit = await client.post(f"/content/{content_id}/submit", headers=headers)
    assert resubmit.status_code == 200
    reject_no_note = await client.post(f"/content/{content_id}/reject", headers=approver, json={})
    assert reject_no_note.status_code == 422
    rejected = await client.post(
        f"/content/{content_id}/reject", headers=approver, json={"note": "Tone too casual for brand"}
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"

    # rejected content can resubmit and get approved
    resubmit2 = await client.post(f"/content/{content_id}/submit", headers=headers)
    assert resubmit2.status_code == 200
    approved = await client.post(f"/content/{content_id}/approve", headers=approver, json={"note": "Ship it"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    history = await client.get(f"/approvals/history/{content_id}", headers=headers)
    actions = [h["action"] for h in history.json()["items"]]
    assert actions[0] == "submitted"
    assert "changes_requested" in actions
    assert "rejected" in actions
    assert actions[-1] == "approved"

    pending = await client.get("/approvals/pending", headers=approver)
    assert pending.status_code == 200
    assert pending.json()["total"] == 0  # approved, no longer pending


async def test_nonapprover_cannot_approve(client, db_engine, unique_email, monkeypatch):
    headers, org, base = await _register_login_org(client, db_engine, unique_email)
    viewer = await _add_member_with_role(client, db_engine, headers, "viewer", base)
    content_id = await _make_content(client, db_engine, headers, monkeypatch)
    await client.post(f"/content/{content_id}/submit", headers=headers)
    res = await client.post(f"/content/{content_id}/approve", headers=viewer, json={"note": "ok"})
    assert res.status_code == 403
    assert "content.approve" in res.json()["detail"]


async def _seed_selected_page(db_engine, org_id: str) -> str:
    async with _session_factory(db_engine)() as s:
        from app.core import security as _sec
        from app.db.registry import User
        from app.social_accounts.models import AccountStatus, SocialAccount, SocialPage

        u = User(
            email=f"owner-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=_sec.hash_password("x" * 12),
            full_name="Fake",
            is_verified=True,
        )
        s.add(u)
        await s.flush()
        account = SocialAccount(
            organization_id=uuid.UUID(org_id),
            platform="facebook",
            external_user_id=f"test-user-{uuid.uuid4().hex[:8]}",
            name="Owner",
            connected_by_user_id=u.id,
            status=AccountStatus.ACTIVE,
        )
        s.add(account)
        await s.flush()
        page = SocialPage(
            organization_id=uuid.UUID(org_id),
            account_id=account.id,
            external_page_id=str(uuid.uuid4().int)[:12],
            name="Test Page",
            category="Business",
            tasks=["CREATE_CONTENT", "ANALYZE"],
            is_selected=True,
            status=AccountStatus.ACTIVE,
        )
        s.add(page)
        await s.commit()
        return str(page.id)


async def test_scheduling_with_idempotency_and_unschedule(client, db_engine, unique_email, monkeypatch):
    headers, org, base = await _register_login_org(client, db_engine, unique_email)
    org_id = headers["X-Organization-Id"]
    page_id = await _seed_selected_page(db_engine, org_id)
    content_id = await _make_content(client, db_engine, headers, monkeypatch)

    # unapproved content cannot schedule
    schedule_now = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2027-02-01T10:00:00+00:00"},
    )
    assert schedule_now.status_code == 409

    await client.post(f"/content/{content_id}/submit", headers=headers)
    approver = await _add_member_with_role(client, db_engine, headers, "approver", base)
    approved = await client.post(f"/content/{content_id}/approve", headers=approver)
    assert approved.status_code == 200, approved.text

    # viewer may not schedule
    viewer = await _add_member_with_role(client, db_engine, headers, "viewer", base)
    deny = await client.post(
        f"/content/{content_id}/schedule",
        headers=viewer,
        json={"page_id": page_id, "scheduled_at": "2027-02-01T10:00:00+00:00"},
    )
    assert deny.status_code == 403

    scheduled = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2027-02-01T10:00:00+00:00", "timezone": "Africa/Nairobi"},
    )
    assert scheduled.status_code == 201, scheduled.text
    first = scheduled.json()

    # idempotent repeat returns the same slot
    again = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2027-02-01T10:00:00+00:00"},
    )
    assert again.status_code == 201
    assert again.json()["schedule_id"] == first["schedule_id"]
    assert again.json()["idempotent"] is True

    detail = await client.get(f"/content/{content_id}", headers=headers)
    assert detail.json()["status"] == "scheduled"

    # naive datetime (no timezone) rejected
    naive = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2027-02-01T10:00:00"},
    )
    assert naive.status_code == 422

    # past time rejected
    past = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2020-02-01T10:00:00+00:00"},
    )
    assert past.status_code == 422

    # unschedule -> slot cancelled
    unschedule = await client.delete(f"/content/{content_id}/schedule", headers=headers)
    assert unschedule.status_code == 204
    resched = await client.get(f"/content/{content_id}/schedule", headers=headers)
    assert resched.json()["scheduled"] is False

    # can schedule again after unschedule (fresh slot)
    fresh = await client.post(
        f"/content/{content_id}/schedule",
        headers=headers,
        json={"page_id": page_id, "scheduled_at": "2027-02-03T11:00:00+00:00"},
    )
    assert fresh.status_code in (200, 201)
