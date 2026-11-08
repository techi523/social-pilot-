"""FastAPI auth dependencies: current user resolution and org context.

Every org-scoped endpoint must go through org_membership_context() so
cross-organization access is impossible by construction.
"""

import uuid
from dataclasses import dataclass

import jwt as pyjwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.db import get_db
from app.core.rbac import Permission, has_permission
from app.organizations.models import (
    Membership,
    Organization,
    OrgRole,
)
from app.users.models import User

CREDENTIALS_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


async def get_current_user(
    request: Request, db: AsyncSession = Depends(get_db)
) -> User:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise CREDENTIALS_ERROR
    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        raise CREDENTIALS_ERROR
    try:
        payload = security.decode_token(token, "access")
    except pyjwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired"
        )
    except pyjwt.PyJWTError:
        raise CREDENTIALS_ERROR

    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise CREDENTIALS_ERROR
    return user


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization: Organization
    membership: Membership

    @property
    def role(self) -> str:
        return self.membership.role.value

    def can(self, permission: Permission) -> bool:
        return has_permission(self.membership.role, permission)


async def get_org_context(
    request: Request,
    org_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OrgContext:
    """Resolve organization from a path param (org_id) or X-Organization-Id.

    Validates that the user holds an active membership; mismatch between the
    path param and the header is rejected to keep tenant routing unambiguous.
    """
    header_raw = request.headers.get("X-Organization-Id") or request.query_params.get("org")
    header_org: uuid.UUID | None = None
    if header_raw:
        try:
            header_org = uuid.UUID(header_raw)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid organization id")
    if org_id is None and header_org is None:
        raise HTTPException(status_code=400, detail="Organization context missing: set X-Organization-Id")
    if org_id is not None and header_org is not None and org_id != header_org:
        raise HTTPException(status_code=400, detail="Organization mismatch between path and header")
    resolved = org_id or header_org

    org = await db.get(Organization, resolved)
    if org is None or org.deleted_at is not None or not org.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")

    res = await db.execute(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.organization_id == resolved,
            Membership.is_active.is_(True),
        )
    )
    membership = res.scalar_one_or_none()
    if membership is None:
        # Do not leak membership existence to other tenants
        raise HTTPException(status_code=403, detail="No access to this organization")
    return OrgContext(user=user, organization=org, membership=membership)


def require_permission(permission: Permission):
    """Dependency guard requiring one permission in current org context."""

    async def _guard(ctx: OrgContext = Depends(get_org_context)) -> OrgContext:
        if not ctx.can(permission):
            raise HTTPException(
                status_code=403,
                detail=f"Missing permission: {permission.value}",
            )
        return ctx

    return _guard


def require_role(*roles: str):
    """Strict role guard (rarely used; prefer permissions)."""

    async def _guard(ctx: OrgContext = Depends(get_org_context)) -> OrgContext:
        if ctx.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return ctx

    return _guard


async def require_super_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_super_admin:
        raise HTTPException(status_code=403, detail="Platform admin required")
    return user
