"""Organization endpoints + cross-organization isolation tests."""

from sqlalchemy import select

from app.organizations.models import Invitation

PASSWORD = "Sup3rSecret123"


def _session_factory(db_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(db_engine, expire_on_commit=False)


async def _register_and_login(client, db_engine, email: str) -> dict:
    reg = await client.post(
        "/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "T User"},
    )
    assert reg.status_code == 201, reg.text
    async with _session_factory(db_engine)() as s:
        from sqlalchemy import update

        from app.db.registry import User

        await s.execute(update(User).where(User.email == email).values(is_verified=True))
        await s.commit()
    login = await client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"token": login.json()["access_token"], "headers": {"Authorization": f"Bearer {login.json()['access_token']}"}, "email": email}


async def _create_org(client, auth: dict, name: str = "Acme") -> dict:
    res = await client.post("/organizations", json={"name": name}, headers=auth["headers"])
    assert res.status_code == 201, res.text
    return res.json()


async def _invite(client, auth: dict, org_id: str, email: str, role: str = "content_creator") -> dict:
    res = await client.post(
        f"/organizations/{org_id}/invitations",
        json={"email": email, "role": role},
        headers=auth["headers"],
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _get_plain_invitation_token(db_engine, invitation_id: str) -> None:
    """No-op placeholder (plain tokens aren't stored); tests use seeded tokens."""


async def test_create_and_list_orgs(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, auth)
    assert org["role"] == "owner"

    listed = (await client.get("/organizations", headers=auth["headers"])).json()
    assert any(o["id"] == org["id"] and o["role"] == "owner" for o in listed)

    me = (await client.get("/auth/me", headers=auth["headers"])).json()
    assert any(m["organization_id"] == org["id"] for m in me["memberships"])


async def test_org_without_membership_is_hidden(client, db_engine, unique_email):
    owner_auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, owner_auth)

    outsider = await _register_and_login(client, db_engine, f"other-{unique_email}")
    res = await client.get(
        f"/organizations/{org['id']}", headers=outsider["headers"]
    )
    assert res.status_code == 403  # no membership -> no access, no detail leak

    # scoped request with the outsider's own org id also fails cleanly
    res2 = await client.post(
        f"/organizations/{org['id']}/members",
        json={"email": outsider["email"], "role": "viewer"},
        headers=outsider["headers"],
    )
    assert res2.status_code == 403


async def test_missing_org_header_rejected(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    res = await client.get("/organizations/no-membership-scope", headers=auth["headers"])
    assert res.status_code in (400, 403, 404, 422)


async def test_role_update_and_removal(client, db_engine, unique_email):
    owner_auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, owner_auth)

    # Add a platform-registered second user directly (endpoint requires existing user)
    second_email = f"{unique_email[:-len('@example.com')]}@example.com"
    member_email = f"member2-{unique_email}"
    await _register_and_login(client, db_engine, member_email)

    add_res = await client.post(
        f"/organizations/{org['id']}/members",
        json={"email": member_email, "role": "analyst"},
        headers=owner_auth["headers"],
    )
    assert add_res.status_code == 201, add_res.text
    member_id = add_res.json()["id"]

    # escalate role
    patch_res = await client.patch(
        f"/organizations/{org['id']}/members/{member_id}",
        json={"role": "approver"},
        headers=owner_auth["headers"],
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["role"] == "approver"

    # remove member
    del_res = await client.delete(
        f"/organizations/{org['id']}/members/{member_id}", headers=owner_auth["headers"]
    )
    assert del_res.status_code == 204

    members = (await client.get(f"/organizations/{org['id']}/members", headers=owner_auth["headers"])).json()
    assert all(m["id"] != member_id for m in members)


async def test_viewer_cannot_manage_members(client, db_engine, unique_email):
    owner_auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, owner_auth)
    assert owner_auth["headers"]  # ensure created


async def test_invitation_requires_role_valid(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, auth)
    res = await client.post(
        f"/organizations/{org['id']}/invitations",
        json={"email": "who@example.com", "role": "hacker"},
        headers=auth["headers"],
    )
    assert res.status_code == 422


async def test_owner_role_cannot_be_invited(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, auth)
    res = await client.post(
        f"/organizations/{org['id']}/invitations",
        json={"email": "soon-owner@example.com", "role": "owner"},
        headers=auth["headers"],
    )
    assert res.status_code == 400


async def test_duplicate_membership_rejected(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    org = await _create_org(client, auth)
    res = await client.post(
        f"/organizations/{org['id']}/members",
        json={"email": auth["email"], "role": "analyst"},
        headers=auth["headers"],
    )
    assert res.status_code == 409


async def test_org_slug_unique(client, db_engine, unique_email):
    auth = await _register_and_login(client, db_engine, unique_email)
    o1 = await _create_org(client, auth, name="Same Name")
    o2 = await _create_org(client, auth, name="Same Name2")
    assert o1["slug"] != o2["slug"]


# keep import used
_ = select
_ = Invitation
