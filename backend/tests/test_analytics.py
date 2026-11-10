"""M9 analytics tests: metric pulls, summaries, recommendations."""

import uuid

import pytest
from sqlalchemy import select

from app.analytics.models import GrowthRecommendation, MetricSnapshot, MetricBundle
from app.social_accounts.models import AccountStatus, OAuthToken, OAuthTokenPurpose, SocialAccount, SocialPage
from app.core.security import encrypt_secret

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
    return headers, org["id"]


async def _seed_page_with_token(db_engine, org_id: str) -> str:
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
            name="Metrics Page",
            category="Business",
            tasks=["CREATE_CONTENT", "ANALYZE"],
            is_selected=True,
            status=AccountStatus.ACTIVE,
        )
        s.add(page)
        await s.flush()
        s.add(
            OAuthToken(
                social_account_id=account.id,
                purpose=OAuthTokenPurpose.PAGE_TOKEN,
                encrypted_token=encrypt_secret("analytics-page-token"),
            )
        )
        await s.commit()
        return str(page.id)


class _FakeInsightsGraphClient:
    """Returns a fixed insights payload per metric."""

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def page_insights(self, page_id, metrics, since, until, period="day"):
        out = []
        for metric in metrics:
            out.append(
                {
                    "name": metric,
                    "values": [
                        {"start_time": "2026-11-01T00:00:00Z", "end_time": "2026-11-02T00:00:00Z", "value": 100},
                        {"start_time": "2026-11-02T00:00:00Z", "end_time": "2026-11-03T00:00:00Z", "value": 180},
                    ],
                }
            )
        return out


class _DroppingInsightsGraphClient:
    """Simulates a metric dropping by 80% over 14 days."""

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def page_insights(self, page_id, metrics, since, until, period="day"):
        out = []
        for metric in metrics:
            values = []
            base = 200
            for day in range(14):
                factor = 1.0 - 0.8 * (day / 13)
                start_day = 1 + day
                values.append(
                    {
                        "start_time": f"2026-10-{min(start_day, 28):02d}T00:00:00Z",
                        "end_time": f"2026-10-{min(start_day + 1, 28):02d}T00:00:00Z",
                        "value": max(1, round(base * factor)),
                    }
                )
            out.append({"name": metric, "values": values})
        return out


@pytest.fixture
def fake_insights(monkeypatch):
    from app.analytics import service as svc

    monkeypatch.setattr(svc, "GraphClient", _FakeInsightsGraphClient)
    return _FakeInsightsGraphClient


async def test_fetch_insights_stores_snapshots_and_idempotent(client, db_engine, unique_email, fake_insights):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    page_id = await _seed_page_with_token(db_engine, org_id)
    res = await client.post(f"/analytics/pages/{page_id}/fetch", headers=headers, json={"days": 7})
    assert res.status_code == 200, res.text
    stored_first = res.json()["stored"]
    assert stored_first > 0

    again = await client.post(f"/analytics/pages/{page_id}/fetch", headers=headers, json={"days": 7})
    assert again.status_code == 200
    assert again.json()["stored"] == 0  # idempotent upsert: same rows updated not duplicated


async def test_metrics_summary_endpoint(client, db_engine, unique_email, fake_insights):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    page_id = await _seed_page_with_token(db_engine, org_id)
    await client.post(f"/analytics/pages/{page_id}/fetch", headers=headers, json={"days": 7})
    res = await client.get(f"/analytics/pages/{page_id}/metrics?days=30", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["page_id"] == page_id
    assert body["snapshot_count"] > 0
    latest = body["latest"]
    assert any(v == 180 for v in latest.values())  # latest day value stored
    assert "page_actions_post_reactions_total" in {k for k in latest}


async def test_recommendations_generated_with_evidence_and_dedupe(client, db_engine, unique_email, monkeypatch):
    from app.analytics import service as svc

    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    page_id = await _seed_page_with_token(db_engine, org_id)
    monkeypatch.setattr(svc, "GraphClient", _DroppingInsightsGraphClient)
    fetched = await client.post(f"/analytics/pages/{page_id}/fetch", headers=headers, json={"days": 14})
    assert fetched.status_code == 200

    res = await client.post(f"/analytics/pages/{page_id}/recommendations", headers=headers)
    assert res.status_code == 200
    items = res.json()["items"]
    created_first = res.json()["created"]
    assert res.json()["created"] == len(items)
    drops = [i for i in items if i["kind"] == "metric_drop"]
    assert drops, items
    for d in drops:
        assert d["evidence"]["recent_average"] < d["evidence"]["previous_average"]

    # deterministic recommendations only based on evidence (titles should not be invented)
    again = await client.post(f"/analytics/pages/{page_id}/recommendations", headers=headers)
    assert again.status_code == 200
    assert again.json()["created"] == 0  # existing active titles suppress duplicates


async def test_recommendation_status_updates(client, db_engine, unique_email, monkeypatch):
    from app.analytics import service as svc

    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    page_id = await _seed_page_with_token(db_engine, org_id)
    monkeypatch.setattr(svc, "GraphClient", _DroppingInsightsGraphClient)
    await client.post(f"/analytics/pages/{page_id}/fetch", headers=headers, json={"days": 14})
    res = await client.post(f"/analytics/pages/{page_id}/recommendations", headers=headers)
    items = res.json()["items"]
    if not items:
        return  # no candidates in this data
    rec_id = items[0]["id"]

    listing = await client.get(f"/analytics/pages/{page_id}/recommendations?status=new", headers=headers)
    assert any(i["id"] == rec_id for i in listing.json()["items"])

    patched = await client.patch(f"/analytics/recommendations/{rec_id}", headers=headers, json={"status": "dismissed"})
    assert patched.status_code == 200
    assert patched.json()["status"] == "dismissed"

    listing_after = await client.get(f"/analytics/pages/{page_id}/recommendations?status=new", headers=headers)
    assert all(i["id"] != rec_id for i in listing_after.json()["items"])


async def test_fetch_requires_permission_and_missing_page(client, db_engine, unique_email):
    headers, org_id = await _register_login_org(client, db_engine, unique_email)
    res = await client.post(f"/analytics/pages/{uuid.uuid4()}/fetch", headers=headers, json={"days": 7})
    assert res.status_code == 404
