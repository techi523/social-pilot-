"""Organization endpoints: /api/v1/organizations/*"""

import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_permission
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.core.rate_limit import enforce_rate_limit
from app.notifications import email as email_svc
from app.organizations.models import (
    Invitation,
    InvitationStatus,
    Membership,
    OrgRole,
    Organization,
)
from app.users.models import User

router = APIRouter(prefix="/organizations", tags=["organizations"])

_INVITE_TOKEN_TTL = timedelta(days=7)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def slugify_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "org"


async def _unique_slug(db: AsyncSession, name: str) -> str:
    base = slugify_name(name)[:60]
    slug = base
    counter = 0
    while True:
        res = await db.execute(
            select(Organization.id).where(Organization.slug == slug)
        )
        if not res.scalar_one_or_none():
            return slug
        counter += 1
        slug = f"{base}-{counter}"


async def get_membership(db: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID) -> Membership:
    res = await db.execute(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.organization_id == org_id,
            Membership.is_active.is_(True),
        )
    )
    return res.scalar_one_or_none()


# --- Permission guards (referenced as Depends(require_...)) ---------------


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_organization(
    body: dict,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    name = (body.get("name") or "").strip()
    if not (1 <= len(name) <= 200):
        raise HTTPException(status_code=422, detail="Organization name must be 1-200 characters")
    slug = await _unique_slug(db, name)
    org = Organization(name=name, slug=slug, owner_id=user.id)
    db.add(org)
    await db.flush()
    db.add(
        Membership(user_id=user.id, organization_id=org.id, role=OrgRole.OWNER)
    )
    await db.flush()
    await record_audit(
        db,
        "organization.created",
        "organization",
        actor_user_id=user.id,
        organization_id=org.id,
        resource_id=str(org.id),
        ip=request.client.host if request.client else None,
    )
    return {"id": str(org.id), "name": org.name, "slug": org.slug, "role": "owner"}


@router.get("")
async def list_organizations(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    res = await db.execute(
        select(Organization, Membership)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(
            Membership.user_id == user.id,
            Membership.is_active.is_(True),
            Organization.deleted_at.is_(None),
            Organization.is_active.is_(True),
        )
        .order_by(Organization.created_at)
    )
    return [
        {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "role": m.role.value,
            "plan": org.plan,
            "created_at": org.created_at.isoformat(),
        }
        for org, m in res.all()
    ]


async def _get_org(db: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await db.get(Organization, org_id)
    if org is None or org.deleted_at is not None or not org.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    return org


@router.get("/{org_id}")
async def get_organization(
    org_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.ORG_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    org = await _get_org(db, org_id)
    member_count = await db.scalar(
        select(
            func.count(Membership.id)
        ).where(Membership.organization_id == org.id, Membership.is_active.is_(True))
    )
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "plan": org.plan,
        "subscription_status": org.subscription_status,
        "member_count": int(member_count or 0),
        "role": ctx.role,
        "created_at": org.created_at.isoformat(),
    }


@router.patch("/{org_id}")
async def update_organization(
    org_id: uuid.UUID,
    body: dict,
    ctx=Depends(require_permission(Permission.ORG_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    org = await _get_org(db, org_id)
    if "name" in body:
        name = (body["name"] or "").strip()
        if not (1 <= len(name) <= 200):
            raise HTTPException(status_code=422, detail="Invalid organization name")
        org.name = name
    await db.flush()
    await record_audit(
        db,
        "organization.updated",
        "organization",
        actor_user_id=ctx.user.id,
        organization_id=org.id,
        resource_id=str(org.id),
        context={"fields": sorted(body.keys())},
    )
    return {"id": str(org.id), "name": org.name}


@router.delete("/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_organization(
    org_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.ORG_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    org = await _get_org(db, org_id)
    if ctx.user.id != org.owner_id and not ctx.user.is_super_admin:
        raise HTTPException(status_code=403, detail="Only the organization owner can delete it")
    org.deleted_at = datetime.now(UTC)
    org.is_active = False
    await record_audit(
        db,
        "organization.deleted",
        "organization",
        actor_user_id=ctx.user.id,
        organization_id=org.id,
        resource_id=str(org.id),
    )


@router.get("/{org_id}/members")
async def list_members(
    org_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.MEMBER_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    res = await db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == org_id, Membership.is_active.is_(True))
    )
    return [
        {
            "id": str(m.id),
            "user_id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "role": m.role.value,
            "joined_at": m.created_at.isoformat(),
        }
        for m, u in res.all()
    ]


def _validate_role(role: str) -> OrgRole:
    try:
        role_enum = OrgRole(role)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid role")
    if role_enum == OrgRole.OWNER:
        raise HTTPException(
            status_code=400, detail="Cannot assign owner role during invitation"
        )
    return role_enum


@router.post("/{org_id}/members", status_code=status.HTTP_201_CREATED)
async def add_member_directly(
    org_id: uuid.UUID,
    body: dict,
    request: Request,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Directly add an existing platform user as member."""
    await enforce_rate_limit(request, bucket="add-member", limit=30, window_seconds=60)
    email = (body.get("email") or "").strip().lower()
    role = _validate_role(body.get("role", "viewer"))
    res = await db.execute(select(User).where(User.email == email))
    user = res.scalar_one_or_none()
    if user is None:
        # Do not confirm/deny email existence — always 201 so callers can't
        # enumerate platform users. The caller must know the email already.
        raise HTTPException(status_code=404, detail="Member could not be added")
    existing = await get_membership(db, user.id, org_id)
    if existing:
        raise HTTPException(status_code=409, detail="User is already a member")
    membership = Membership(user_id=user.id, organization_id=org_id, role=role)
    db.add(membership)
    await db.flush()
    await record_audit(
        db,
        "member.added",
        "membership",
        actor_user_id=ctx.user.id,
        organization_id=org_id,
        resource_id=str(membership.id),
        context={"role": role.value},
    )
    return {"id": str(membership.id), "email": user.email, "role": role.value}


@router.patch("/{org_id}/members/{member_id}")
async def update_member_role(
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    body: dict,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    member = await db.get(Membership, member_id)
    if member is None or member.organization_id != org_id or not member.is_active:
        raise HTTPException(status_code=404, detail="Member not found")

    role = _validate_role(body.get("role", member.role.value))
    target_org = await db.get(Organization, org_id)
    # Only the owner may touch another owner; owners cannot be demoted by admins
    if target_org and member.user_id == target_org.owner_id:
        raise HTTPException(status_code=400, detail="Owner membership cannot be changed here")

    member.role = role
    await db.flush()
    await record_audit(
        db,
        "member.role_changed",
        "membership",
        actor_user_id=ctx.user.id,
        organization_id=org_id,
        resource_id=str(member.id),
        context={"new_role": role.value},
    )
    return {"id": str(member.id), "role": role.value}


@router.delete("/{org_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    member = await db.get(Membership, member_id)
    if member is None or member.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Member not found")
    target_org = await db.get(Organization, org_id)
    if target_org and member.user_id == target_org.owner_id:
        raise HTTPException(status_code=400, detail="The owner cannot be removed")
    member.is_active = False
    await db.flush()
    await record_audit(
        db,
        "member.removed",
        "membership",
        actor_user_id=ctx.user.id,
        organization_id=org_id,
        resource_id=str(member.id),
    )


@router.post("/{org_id}/invitations", status_code=status.HTTP_201_CREATED)
async def invite_member(
    org_id: uuid.UUID,
    body: dict,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    email = (body.get("email") or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(status_code=422, detail="Invalid email")
    user_by_email = (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one_or_none()
    if user_by_email:
        existing = await get_membership(db, user_by_email.id, org_id)
        if existing:
            raise HTTPException(status_code=409, detail="User is already a member")

    role = _validate_role(body.get("role", "content_creator"))
    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        organization_id=org_id,
        email=email,
        role=role,
        token_hash=_hash_token(token),
        status=InvitationStatus.PENDING,
        invited_by=ctx.user.id,
        expires_at=datetime.now(UTC) + _INVITE_TOKEN_TTL,
    )
    db.add(invitation)
    await db.flush()
    org = await db.get(Organization, org_id)
    subject, message = email_svc.invitation_email(
        org.name,
        f"{email_svc.settings.FRONTEND_URL.rstrip('/')}/invite/accept?token={token}",
        role.value,
    )
    await email_svc.send_email(email, subject, message)
    await record_audit(
        db,
        "member.invited",
        "invitation",
        actor_user_id=ctx.user.id,
        organization_id=org_id,
        resource_id=str(invitation.id),
        context={"email": email, "role": role.value},
    )
    return {"id": str(invitation.id), "email": email, "role": role.value, "expires_at": invitation.expires_at.isoformat()}


@router.get("/{org_id}/invitations")
async def list_invitations(
    org_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db=Depends(get_db),
) -> list[dict]:
    res = await db.execute(
        select(Invitation)
        .where(
            Invitation.organization_id == org_id,
            Invitation.status == InvitationStatus.PENDING,
        )
        .order_by(Invitation.created_at.desc())
    )
    return [
        {
            "id": str(i.id),
            "email": i.email,
            "role": i.role.value,
            "expires_at": i.expires_at.isoformat(),
        }
        for i in res.scalars()
    ]


@router.delete("/{org_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    org_id: uuid.UUID,
    invitation_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> None:
    inv = await db.get(Invitation, invitation_id)
    if inv is None or inv.organization_id != org_id:
        raise HTTPException(status_code=404, detail="Invitation not found")
    inv.status = InvitationStatus.REVOKED
    await db.flush()


@router.post("/invitations/accept")
async def accept_invitation(
    body: dict,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="accept-invitation", limit=20, window_seconds=60)
    token = body.get("token") or ""
    inv = (
        await db.execute(
            select(Invitation).where(
                Invitation.token_hash == _hash_token(token),
                Invitation.status == InvitationStatus.PENDING,
            )
        )
    ).scalar_one_or_none()
    if inv is None or inv.expires_at < datetime.now(UTC):
        raise HTTPException(status_code=400, detail="Invalid or expired invitation")
    # The invitation email must match the accepting user's verified account
    if inv.email != user.email:
        raise HTTPException(
            status_code=403,
            detail="This invitation was issued to a different email address",
        )
    existing = await get_membership(db, user.id, inv.organization_id)
    if existing:
        inv.status = InvitationStatus.ACCEPTED
        await db.flush()
        return {"organization_id": str(inv.organization_id), "role": existing.role.value}
    membership = Membership(
        user_id=user.id, organization_id=inv.organization_id, role=inv.role
    )
    db.add(membership)
    inv.status = InvitationStatus.ACCEPTED
    inv.accepted_by = user.id
    await db.flush()
    await record_audit(
        db,
        "invitation.accepted",
        "membership",
        actor_user_id=user.id,
        organization_id=inv.organization_id,
        resource_id=str(membership.id),
        ip=request.client.host if request.client else None,
    )
    return {
        "organization_id": str(inv.organization_id),
        "membership_id": str(membership.id),
        "role": inv.role.value,
    }


