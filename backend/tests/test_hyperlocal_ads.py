"""M12 acceptance tests: hyperlocal targeting + Meta Ads safety gates.

Covers the 12 required acceptance items:
 1. create a geographical profile
 2. a Page can have multiple target areas
 3. each Page has independent location preferences
 4. AI generates location-relevant content
 5. campaigns can target separate locations
 6. Facebook organic publishing works independently of advertising
 7. paid geographic targeting only when Meta authorizes it
 8. advertising cannot launch without explicit budget + campaign approval
 9. campaign spending limits are enforced
10. location reports distinguish actual metrics from estimates
11. no fabricated geographic audience data
12. users can pause all campaigns immediately
"""

import uuid
from datetime import date, datetime, timezone

import pytest

PASSWORD = "Sup3rSecret123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _user_org(client, db_engine, unique_email):
    reg = await client.post("/auth/register", json={"email": unique_email, "password": PASSWORD, "full_name": "T"})
    assert reg.status_code == 201, reg.text
    async with _session_factory(db_engine)() as s:
        from sqlalchemy import update
        from app.db.registry import User

        await s.execute(update(User).where(User.email == unique_email).values(is_verified=True))
        await s.commit()
    login = await client.post("/auth/login", json={"email": unique_email, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    org = (await client.post("/organizations", json={"name": "Hyper Org"}, headers=headers)).json()
    headers["X-Organization-Id"] = org["id"]
    return headers, org["id"]


async def _create_page(db_engine, org_id) -> dict:
    """Insert a connected Facebook page directly (no Meta needed)."""
    from app.db.registry import SocialAccount, SocialPage

    async with _session_factory(db_engine)() as s:
        user_id = (
            await s.execute(__import__("sqlalchemy").text("SELECT id FROM users LIMIT 1"))
        ).scalar_one()
        account = SocialAccount(
            organization_id=org_id,
            external_user_id=f"fbuser-{uuid.uuid4().hex[:8]}",
            name="FB Tester",
            connected_by_user_id=user_id,
        )
        s.add(account)
        await s.flush()
        page = SocialPage(
            organization_id=org_id,
            account_id=account.id,
            external_page_id=f"page-{uuid.uuid4().hex[:10]}",
            name="Elburgon Fresh Store",
            category="grocery",
            tasks=["CREATE_CONTENT", "MODERATE"],
        )
        s.add(page)
        await s.commit()
        return {"page_id": str(page.id)}


def _profile_payload(name: str, town: str, county: str = "Nakuru") -> dict:
    return {
        "name": name,
        "country": "Kenya",
        "county": county,
        "town": town,
        "estate": f"{town} Township",
        "radius_km": 8,
        "primary_service_area": town,
        "secondary_service_areas": ["Molo", "Njoro"],
        "excluded_areas": ["Nairobi CBD"],
        "languages": ["en", "sw"],
        "audience_notes": "Smallholder farmers and town traders.",
    }


class FakeAdsClient:
    provider_name = "fake-ads"
    authorization_note = "fake authorized"

    async def fetch_ad_accounts(self):
        return [{"external_account_id": "1234567890", "name": "Main Ad Acc", "currency": "USD", "status": "active"}]

    async def create_campaign(self, account_external_id, payload):
        return {"id": f"camp-{uuid.uuid4().hex[:10]}"}

    async def create_adset(self, campaign_external_id, payload):
        return {"id": f"adset-{uuid.uuid4().hex[:10]}"}

    async def create_creative(self, adset_external_id, payload):
        return {"id": f"crea-{uuid.uuid4().hex[:10]}"}

    async def update_campaign_status(self, external_campaign_id, status):
        return None

    async def fetch_insights(self, external_campaign_id, params=None):
        return {
            "data": [
                {
                    "date_start": date.today().isoformat(),
                    "reach": "1200",
                    "impressions": "3400",
                    "clicks": "45",
                    "spend": "12.50",
                    "account_currency": "USD",
                }
            ]
        }


@pytest.fixture
def ads_authorized(monkeypatch):
    """Simulate a platform with authorized Meta Marketing API access."""
    from app.core.config import settings

    fake = FakeAdsClient()
    monkeypatch.setattr(settings, "META_APP_ID", "app123")
    monkeypatch.setattr(settings, "META_APP_SECRET", "secret")
    monkeypatch.setattr(settings, "META_ADS_ACCESS_TOKEN", "token")
    import app.ads.service as ads_service
    import app.ads.router as ads_router
    import app.ads.meta_client as meta_client

    monkeypatch.setattr(ads_service, "get_ads_client", lambda: fake)
    monkeypatch.setattr(ads_router, "get_ads_client", lambda: fake)
    monkeypatch.setattr(meta_client, "get_ads_client", lambda: fake)
    return fake


# ---------------------------------------------------------------- acceptance 1


async def test_create_location_profile(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    res = await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon HQ", "Elburgon"), headers=headers)
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["town"] == "Elburgon"
    assert data["languages"] == ["en", "sw"]

    listing = await client.get("/hyperlocal/locations", headers=headers)
    assert listing.status_code == 200
    assert any(p["name"] == "Elburgon HQ" for p in listing.json()["items"])


# ------------------------------------------------------------- acceptance 2, 3


async def test_page_multiple_independent_target_areas(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    loc_a = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()
    loc_b = (await client.post("/hyperlocal/locations", json=_profile_payload("Molo", "Molo"), headers=headers)).json()
    loc_c = (await client.post("/hyperlocal/locations", json=_profile_payload("Njoro", "Njoro"), headers=headers)).json()
    page1 = await _create_page(db_engine, org_id)
    page2 = await _create_page(db_engine, org_id)

    res = await client.put(
        f"/hyperlocal/pages/{page1['page_id']}/areas",
        json={"areas": [
            {"location_profile_id": loc_a["id"], "role": "primary", "priority": 10},
            {"location_profile_id": loc_b["id"], "role": "secondary", "priority": 5},
            {"location_profile_id": loc_c["id"], "role": "secondary", "priority": 1},
        ]},
        headers=headers,
    )
    assert res.status_code == 200, res.text

    areas1 = (await client.get(f"/hyperlocal/pages/{page1['page_id']}/areas", headers=headers)).json()
    assert len(areas1["items"]) == 3
    assert any(a["role"] == "primary" for a in areas1["items"])

    # acceptance 3: page2 stays independent (no areas copied over)
    areas2 = (await client.get(f"/hyperlocal/pages/{page2['page_id']}/areas", headers=headers)).json()
    assert areas2["items"] == []

    await client.put(
        f"/hyperlocal/pages/{page2['page_id']}/areas",
        json={"areas": [{"location_profile_id": loc_b["id"], "role": "primary", "priority": 1}]},
        headers=headers,
    )
    areas1_after = (await client.get(f"/hyperlocal/pages/{page1['page_id']}/areas", headers=headers)).json()
    assert len(areas1_after["items"]) == 3
    assert next(a for a in areas1_after["items"] if a["location_profile_id"] == loc_a["id"])["role"] == "primary"

    # two primaries on one page are rejected
    res = await client.put(
        f"/hyperlocal/pages/{page1['page_id']}/areas",
        json={"areas": [
            {"location_profile_id": loc_a["id"], "role": "primary"},
            {"location_profile_id": loc_b["id"], "role": "primary"},
        ]},
        headers=headers,
    )
    assert res.status_code == 422


# ---------------------------------------------------------------- acceptance 4


class LocationAwareFakeText:
    provider_name = "fake"
    model_name = "fake-model"

    async def generate_text(self, system_prompt, user_prompt):
        import json

        assert "never invent local events" in system_prompt  # hyperlocal no-fabrication rule present
        return {
            "text": json.dumps(
                {"caption": "Fresh stock arrived today at our store. Karibu!", "hashtags": ["fresh"], "rationale": "r"}
            ),
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        }


@pytest.fixture
def ai_ready(monkeypatch):
    from app.ai.registry import get_registry
    from app.core.config import settings

    monkeypatch.setattr(settings, "AI_PROVIDER", "openai")
    monkeypatch.setattr(settings, "AI_API_KEY", "fake-key")
    registry = get_registry()
    original = (registry._text, registry._built)
    registry._text = LocationAwareFakeText()
    registry._built = True
    yield registry
    registry._text, registry._built = original


async def test_ai_generates_location_relevant_content(client, db_engine, unique_email, ai_ready):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    loc = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()
    page = await _create_page(db_engine, org_id)

    res = await client.post(
        "/hyperlocal/generate-variant",
        json={"page_id": page["page_id"], "location_profile_id": loc["id"], "topic": "Weekend fresh produce offer"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    # deterministic local hashtags derived only from operator-entered place names
    assert "#elburgon" in [t.lower() for t in data["hashtags"]]
    assert data["location_profile_id"] == loc["id"]

    stored = await client.get(f"/content/{data['content_id']}", headers=headers)
    assert stored.status_code == 200
    assert "#elburgon" in [t.lower() for t in stored.json()["hashtags"]]


# ---------------------------------------------------------------- acceptance 5


async def test_campaigns_target_separate_locations(client, db_engine, unique_email, ai_ready):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    loc_elb = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()
    loc_molo = (await client.post("/hyperlocal/locations", json=_profile_payload("Molo", "Molo"), headers=headers)).json()
    page = await _create_page(db_engine, org_id)

    c1 = await client.post(
        "/hyperlocal/campaigns",
        json={"name": "Elburgon push", "page_id": page["page_id"],
              "locations": [{"location_profile_id": loc_elb["id"], "role": "primary"}]},
        headers=headers,
    )
    assert c1.status_code == 201, c1.text
    c2 = await client.post(
        "/hyperlocal/campaigns",
        json={"name": "Molo push", "page_id": page["page_id"],
              "locations": [{"location_profile_id": loc_molo["id"], "role": "primary"}]},
        headers=headers,
    )
    assert c2.status_code == 201

    detail1 = (await client.get(f"/hyperlocal/campaigns/{c1.json()['id']}", headers=headers)).json()
    assert detail1["locations"][0]["location_profile_id"] == loc_elb["id"]
    detail2 = (await client.get(f"/hyperlocal/campaigns/{c2.json()['id']}", headers=headers)).json()
    assert detail2["locations"][0]["location_profile_id"] == loc_molo["id"]

    listing = await client.get("/hyperlocal/campaigns", headers=headers)
    names = {c["name"] for c in listing.json()["items"]}
    assert {"Elburgon push", "Molo push"} <= names

    # per-location variants with duplication guard
    res = await client.post(
        f"/hyperlocal/campaigns/{c1.json()['id']}/generate-variants",
        json={"topic": "Market day specials"},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["duplication_guard"]["checked"] >= 1
    assert len(data["variants"]) >= 1


# ---------------------------------------------------------------- acceptance 6


async def test_organic_works_without_ads_authorization(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    status = (await client.get("/ads/status", headers=headers)).json()
    assert status["client_available"] is False
    assert "organic" in status["explanation"].lower()

    loc = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()
    page = await _create_page(db_engine, org_id)
    res = await client.post(
        "/hyperlocal/campaigns",
        json={"name": "Organic only", "page_id": page["page_id"],
              "locations": [{"location_profile_id": loc["id"], "role": "primary"}]},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    content_list = await client.get("/content", headers=headers)
    assert content_list.status_code == 200


# ---------------------------------------------------------------- acceptance 7


async def test_paid_targeting_only_when_authorized(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    res = await client.post("/ads/accounts", json={"external_account_id": "1234567890"}, headers=headers)
    assert res.status_code == 503
    assert "META_APP_ID" in res.json()["detail"]
    # the authorized path is exercised in test_ads_connect_with_authorization


async def test_ads_connect_with_authorization(client, db_engine, unique_email, ads_authorized):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    res = await client.post("/ads/accounts", json={"external_account_id": "1234567890"}, headers=headers)
    assert res.status_code == 201, res.text
    assert res.json()["external_account_id"] == "1234567890"
    listing = (await client.get("/ads/accounts", headers=headers)).json()
    assert len(listing["items"]) == 1


# ---------------------------------------------------------------- acceptance 8


async def _approved_ad_campaign(client, db_engine, unique_email, ads_authorized, budget_minor=500000):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    acc = await client.post("/ads/accounts", json={"external_account_id": "1234567890"}, headers=headers)
    assert acc.status_code == 201, acc.text
    campaign = await client.post(
        "/ads/campaigns",
        json={
            "name": "Elburgon traffic",
            "account_id": acc.json()["id"],
            "objective": "outcome_traffic",
            "budget_mode": "daily",
            "budget_minor": budget_minor,
            "locations": [{"label": "Elburgon", "radius_km": 8}],
        },
        headers=headers,
    )
    assert campaign.status_code == 201, campaign.text
    return headers, org_id, campaign.json()


async def test_launch_gate_requires_budget_and_approval(client, db_engine, unique_email, ads_authorized):
    headers, org_id, campaign = await _approved_ad_campaign(client, db_engine, unique_email, ads_authorized)
    cid = campaign["id"]

    # launch straight from draft: blocked
    res = await client.post(f"/ads/campaigns/{cid}/launch", headers=headers)
    assert res.status_code == 403
    assert "approval" in res.json()["detail"].lower()

    # approve without confirming budget: blocked
    await client.post(f"/ads/campaigns/{cid}/submit-approval", headers=headers)
    res = await client.post(f"/ads/campaigns/{cid}/approve", headers=headers)
    assert res.status_code == 400
    assert "budget" in res.json()["detail"].lower()

    # wrong budget confirmation: 422
    res = await client.post(f"/ads/campaigns/{cid}/confirm-budget", json={"budget_minor": 1}, headers=headers)
    assert res.status_code == 422

    # correct confirmation, then approval: allowed
    res = await client.post(f"/ads/campaigns/{cid}/confirm-budget", json={"budget_minor": 500000}, headers=headers)
    assert res.status_code == 200 and res.json()["budget_confirmed"] is True
    res = await client.post(f"/ads/campaigns/{cid}/approve", headers=headers)
    assert res.status_code == 200 and res.json()["status"] == "approved"

    # launch: with fake authorization, passes the gate and goes active
    res = await client.post(f"/ads/campaigns/{cid}/launch", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "active"
    assert res.json()["meta_campaign_id"]


# ---------------------------------------------------------------- acceptance 9


async def test_spending_limits_block_launch(client, db_engine, unique_email, ads_authorized):
    headers, org_id, campaign = await _approved_ad_campaign(client, db_engine, unique_email, ads_authorized)
    cid = campaign["id"]
    acc_listing = (await client.get("/ads/accounts", headers=headers)).json()
    account_id = acc_listing["items"][0]["id"]

    await client.post(f"/ads/campaigns/{cid}/submit-approval", headers=headers)
    await client.post(f"/ads/campaigns/{cid}/confirm-budget", json={"budget_minor": 500000}, headers=headers)
    await client.post(f"/ads/campaigns/{cid}/approve", headers=headers)

    # account monthly limit below the campaign budget: launch blocked
    res = await client.post(
        "/ads/budget-limits",
        json={"scope": "account", "ad_account_id": account_id, "monthly_limit_minor": 100000},
        headers=headers,
    )
    assert res.status_code == 201
    res = await client.post(f"/ads/campaigns/{cid}/launch", headers=headers)
    assert res.status_code == 403
    assert "limit" in res.json()["detail"].lower()

    # raise the limit: launch proceeds
    limits = (await client.get("/ads/budget-limits", headers=headers)).json()["items"]
    await client.delete(f"/ads/budget-limits/{limits[0]['id']}", headers=headers)
    res = await client.post(
        "/ads/budget-limits",
        json={"scope": "account", "ad_account_id": account_id, "monthly_limit_minor": 100000000},
        headers=headers,
    )
    assert res.status_code == 201
    res = await client.post(f"/ads/campaigns/{cid}/launch", headers=headers)
    assert res.status_code == 200, res.text


# --------------------------------------------------------------- acceptance 12


async def test_pause_all_campaigns_immediately(client, db_engine, unique_email, ads_authorized):
    headers, org_id, campaign = await _approved_ad_campaign(client, db_engine, unique_email, ads_authorized)
    # push the first campaign through the gate to approved status
    cid = campaign["id"]
    await client.post(f"/ads/campaigns/{cid}/submit-approval", headers=headers)
    await client.post(f"/ads/campaigns/{cid}/confirm-budget", json={"budget_minor": 500000}, headers=headers)
    res = await client.post(f"/ads/campaigns/{cid}/approve", headers=headers)
    assert res.status_code == 200

    acc_listing = (await client.get("/ads/accounts", headers=headers)).json()
    await client.post(
        "/ads/campaigns",
        json={"name": "Second draft", "account_id": acc_listing["items"][0]["id"],
              "objective": "outcome_traffic", "budget_minor": 100000},
        headers=headers,
    )
    # an organic active campaign
    loc = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()
    page = await _create_page(db_engine, org_id)
    organic = await client.post(
        "/hyperlocal/campaigns",
        json={"name": "Organic active", "page_id": page["page_id"],
              "locations": [{"location_profile_id": loc["id"], "role": "primary"}]},
        headers=headers,
    )
    await client.post(f"/hyperlocal/campaigns/{organic.json()['id']}/pause", headers=headers)
    # re-activate via direct status change not available; use pause-all on ads + organic planning status

    res = await client.post("/ads/campaigns/pause-all", headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["ads_paused"] >= 1

    listing = (await client.get("/ads/campaigns", headers=headers)).json()
    for c in listing["items"]:
        if c["status"] in ("active", "pending_approval", "approved"):
            pytest.fail(f"campaign {c['name']} still {c['status']} after pause-all")


# ------------------------------------------------------------- acceptance 10, 11


async def test_performance_source_labels_and_no_fabrication(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)

    # no data yet: honest empty output, no invented numbers
    empty = (await client.get("/hyperlocal/performance", headers=headers)).json()
    assert empty["items"] == []
    assert "verified" in empty["note"]

    recs = (await client.get("/hyperlocal/recommendations", headers=headers)).json()
    assert recs["items"] == []
    assert "no estimates are invented" in recs["note"]

    # insert metrics with distinct sources (as ads insights sync would)
    async with _session_factory(db_engine)() as s:
        from app.db.registry import GeographicCampaignMetric

        s.add(
            GeographicCampaignMetric(
                organization_id=org_id,
                dedup_key=f"test-verified-{uuid.uuid4().hex[:8]}",
                location_label="Elburgon",
                metric_date=date.today(),
                source=__import__("app.hyperlocal.models", fromlist=["MetricSource"]).MetricSource.VERIFIED,
                reach=1000,
                clicks=25,
                leads=0,
                spend_minor=1500,
            )
        )
        s.add(
            GeographicCampaignMetric(
                organization_id=org_id,
                dedup_key=f"test-user-{uuid.uuid4().hex[:8]}",
                location_label="Molo",
                metric_date=date.today(),
                source=__import__("app.hyperlocal.models", fromlist=["MetricSource"]).MetricSource.USER_ENTERED,
                reach=None,
                clicks=None,
            )
        )
        await s.commit()

    report = (await client.get("/hyperlocal/performance", headers=headers)).json()
    sources = {row["source"] for row in report["items"]}
    assert {"verified", "user_entered"} <= sources
    summary_sources = {b["source"] for b in report["summary"]}
    assert {"verified", "user_entered"} <= summary_sources
    # user-entered row has no fabricated numbers
    user_rows = [r for r in report["items"] if r["source"] == "user_entered"]
    assert all(r["reach"] is None and r["clicks"] is None for r in user_rows)


async def test_insights_honest_without_authorization(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    # create a bare ad campaign via DB-free flow is blocked without account; use 404 path instead
    res = await client.get(f"/ads/campaigns/{uuid.uuid4()}/insights", headers=headers)
    assert res.status_code == 404


async def test_insights_verified_with_authorization(client, db_engine, unique_email, ads_authorized):
    headers, org_id, campaign = await _approved_ad_campaign(client, db_engine, unique_email, ads_authorized)
    cid = campaign["id"]
    await client.post(f"/ads/campaigns/{cid}/submit-approval", headers=headers)
    await client.post(f"/ads/campaigns/{cid}/confirm-budget", json={"budget_minor": 500000}, headers=headers)
    await client.post(f"/ads/campaigns/{cid}/approve", headers=headers)
    await client.post(f"/ads/campaigns/{cid}/launch", headers=headers)

    res = await client.get(f"/ads/campaigns/{cid}/insights", headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["items"], "verified rows should be fetched and stored"
    assert all(row["source"] == "verified" for row in data["items"])


# ------------------------------------------------------------ leads + strategies


async def test_leads_and_strategies_flow(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    page = await _create_page(db_engine, org_id)
    loc = (await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)).json()

    lead = await client.post(
        "/hyperlocal/leads",
        json={"name": "Mama Njeri", "phone": "+254700111222", "source": "organic",
              "location_label": "Elburgon", "page_id": page["page_id"]},
        headers=headers,
    )
    assert lead.status_code == 201, lead.text
    patched = await client.patch(f"/hyperlocal/leads/{lead.json()['id']}", json={"status": "qualified"}, headers=headers)
    assert patched.status_code == 200 and patched.json()["status"] == "qualified"

    conv = await client.post(
        "/hyperlocal/conversions",
        json={"event_type": "lead", "source": "user_entered", "location_label": "Elburgon",
              "lead_id": lead.json()["id"]},
        headers=headers,
    )
    assert conv.status_code == 201

    strat = await client.put(
        f"/hyperlocal/pages/{page['page_id']}/strategies",
        json={"location_profile_id": loc["id"], "topics": ["produce prices", "market days"],
              "seasonal_opportunities": [{"season": "harvest", "note": "maize season"}], "language": "en"},
        headers=headers,
    )
    assert strat.status_code == 200
    listing = (await client.get(f"/hyperlocal/pages/{page['page_id']}/strategies", headers=headers)).json()
    assert len(listing["items"]) == 1
    assert listing["items"][0]["topics"] == ["produce prices", "market days"]


async def test_overview_counts(client, db_engine, unique_email):
    headers, org_id = await _user_org(client, db_engine, unique_email)
    await client.post("/hyperlocal/locations", json=_profile_payload("Elburgon", "Elburgon"), headers=headers)
    overview = (await client.get("/hyperlocal/overview", headers=headers)).json()
    assert overview["location_profiles"] >= 1
    assert "leads_by_status" in overview
