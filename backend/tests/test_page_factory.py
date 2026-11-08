"""Page Factory tests: eligibility honesty, manual flow, branding, strategy."""

import uuid

from sqlalchemy import select

from app.page_factory.models import PageCreationRequest, PageCreationStatus
from app.social_accounts.models import AccountStatus, OAuthToken, SocialPage, SocialAccount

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


async def _connect_fake_pages(db_engine, org_id: str, external_ids: list[str] | None = None):
    """Seed connected pages - the post-manual-creation OAuth connection state."""
    if external_ids is None:
        external_ids = ["777888999"]
    async with _session_factory(db_engine)() as s:
        account = SocialAccount(
            organization_id=uuid.UUID(org_id),
            platform="facebook",
            external_user_id=f"test-user-{uuid.uuid4().hex[:8]}",
            name="Owner",
            connected_by_user_id=None,
            status=AccountStatus.ACTIVE,
        )
        # connected_by_user_id is NOT NULL; create a placeholder user as owner
        from app.db.registry import User

        from app.core import security as _sec

        u = User(email=f"owner-{uuid.uuid4().hex[:8]}@example.com", hashed_password=_sec.hash_password("x" * 12), full_name="Fake", is_verified=True)
        s.add(u)
        await s.flush()
        account.connected_by_user_id = u.id
        s.add(account)
        await s.flush()
        created = []
        for eid in external_ids:
            page = SocialPage(
                organization_id=uuid.UUID(org_id),
                account_id=account.id,
                external_page_id=eid,
                name=f"Page {eid}",
                category="Business",
                tasks=["CREATE_CONTENT", "ANALYZE"],
                is_selected=True,
                status=AccountStatus.ACTIVE,
            )
            s.add(page)
            created.append(page)
        await s.commit()
    return created


async def test_eligibility_reports_manual_flow_required(client, db_engine, unique_email):
    headers, org = await _user_org(client, db_engine, unique_email)
    res = await client.get("/page-factory/eligibility", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["direct_api_creation_available"] is False  # honest, verified against current Meta docs
    assert body["supported_flow"] == "assisted_manual_creation"
    assert body["manual_creation_url"].startswith("https://www.facebook.com/pages/create")
    assert "auto_setup_after_connection" in body


async def test_create_and_list_requests(client, db_engine, unique_email):
    headers, org = await _user_org(client, db_engine, unique_email)
    res = await client.post(
        "/page-factory/requests",
        json={
            "page_name": "My Coffee Shop",
            "category": "Cafe",
            "website": "https://coffeeshop.example",
        },
        headers=headers,
    )
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "awaiting_manual_creation"
    assert body["page_name"] == "My Coffee Shop"

    listed = (await client.get("/page-factory/requests", headers=headers)).json()
    assert any(r["id"] == body["id"] for r in listed)

    # invalid website rejected
    bad = await client.post(
        "/page-factory/requests",
        json={"page_name": "X", "category": "Cafe", "website": "no-scheme.example"},
        headers=headers,
    )
    assert bad.status_code == 422


async def test_complete_manual_step_and_link_page(client, db_engine, unique_email):
    headers, org = await _user_org(client, db_engine, unique_email)
    created = await client.post(
        "/page-factory/requests",
        json={"page_name": "Shop", "category": "Retail"},
        headers=headers,
    )
    request_id = created.json()["id"]

    step1 = await client.post(
        f"/page-factory/requests/{request_id}/complete-manual-step",
        json={"step": "created_page_on_facebook"},
        headers=headers,
    )
    assert step1.json()["manual_steps_completed"] == ["created_page_on_facebook"]

    pages = await _connect_fake_pages(db_engine, org["id"])
    link = await client.post(
        f"/page-factory/requests/{request_id}/link-page",
        json={"connected_page_id": str(pages[0].id)},
        headers=headers,
    )
    assert link.status_code == 200
    assert link.json()["status"] == "connected"
    assert link.json()["connected_page_id"] == str(pages[0].id)

    # cross-org linking blocked
    other_user = f"other-{unique_email}"
    h2, org2 = await _user_org(client, db_engine, other_user)
    r2 = await client.post(
        f"/page-factory/requests/{request_id}/link-page",
        json={"connected_page_id": str(pages[0].id)},
        headers=h2,
    )
    assert r2.status_code == 404  # hidden, not leaking existence


async def test_brand_profile_update(client, db_engine, unique_email):
    headers, org = await _user_org(client, db_engine, unique_email)
    pages = await _connect_fake_pages(db_engine, org["id"], ["111", "222"])
    page_id = str(pages[0].id)

    res = await client.post(
        f"/page-factory/pages/{page_id}/brand",
        json={
            "colors": {"primary": "#1a2b3c", "accent": "#ff0000"},
            "tone": "Friendly, helpful",
            "mission": "Serve great coffee",
            "tagline": "Brewed daily",
            "verified_facts": {"email": "hi@shop.example"},
        },
        headers=headers,
    )
    assert res.status_code == 200
    brand = res.json()["brand_profile"]
    assert brand["tagline"] == "Brewed daily"
    assert brand["colors"]["accent"] == "#ff0000"

    # strategy
    strat = await client.post(
        f"/page-factory/pages/{page_id}/strategy",
        json={
            "pillars": ["Daily specials", "Behind the counter", "Customer stories"],
            "tone": "Warm",
            "posting_frequency": "4x/week",
            "languages": ["en"],
        },
        headers=headers,
    )
    assert strat.status_code == 200
    assert strat.json()["content_strategy"]["posting_frequency"] == "4x/week"

    # persisted on the page row
    page_detail = (await client.get(f"/pages/{page_id}", headers=headers)).json()
    assert page_detail["is_selected"] is True


async def test_api_attempt_without_account_conflicts(client, db_engine, unique_email, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "META_APP_ID", "test-app-id")
    monkeypatch.setattr(app_settings, "META_APP_SECRET", "test-app-secret")
    headers, org = await _user_org(client, db_engine, unique_email)
    created = await client.post(
        "/page-factory/requests",
        json={"page_name": "Shop", "category": "Retail"},
        headers=headers,
    )
    request_id = created.json()["id"]
    res = await client.post(f"/page-factory/requests/{request_id}/attempt-api-create", headers=headers)
    assert res.status_code == 409  # must connect an account first
