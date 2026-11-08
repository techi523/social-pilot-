"""Connected Page management: /api/v1/pages"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_org_context, require_permission
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.social_accounts.models import AccountStatus, SocialAccount, SocialPage
from app.users.models import User

router = APIRouter(prefix="/pages", tags=["pages"])


def _serialize_page(page: SocialPage) -> dict:
    return {
        "id": str(page.id),
        "org_id": str(page.organization_id),
        "account_id": str(page.account_id),
        "external_page_id": page.external_page_id,
        "name": page.name,
        "category": page.category,
        "username": page.username,
        "tasks": page.tasks or [],
        "status": page.status.value,
        "is_selected": page.is_selected,
        "assigned_user_id": str(page.assigned_user_id) if page.assigned_user_id else None,
        "timezone": page.timezone,
        "connected_at": page.connected_at.isoformat(),
    }


@router.get("")
async def list_pages(
    ctx=Depends(get_org_context),
    db: AsyncSession = Depends(get_db),
    platform: str = "facebook",
    include_revoked: bool = False,
) -> list[dict]:
    q = select(SocialPage).where(
        SocialPage.organization_id == ctx.organization.id,
        SocialPage.platform == platform,
    )
    if not include_revoked:
        q = q.where(SocialPage.status != AccountStatus.REVOKED)
    pages = (await db.execute(q.order_by(SocialPage.name))).scalars().all()
    return [_serialize_page(p) for p in pages]


@router.get("/{page_id}")
async def get_page(
    page_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    return _serialize_page(page)


@router.patch("/{page_id}/select")
async def select_page(
    page_id: uuid.UUID,
    request: Request,
    ctx=Depends(require_permission(Permission.PAGE_EDIT)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    body = await request.json() if request.headers.get("content-length") else {}
    selected = bool(body.get("is_selected", not page.is_selected))
    page.is_selected = selected
    await db.flush()
    await record_audit(
        db, "page.selection_changed", "social_page",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(page.id),
        context={"is_selected": selected},
    )
    return {"id": str(page.id), "is_selected": selected}


@router.patch("/{page_id}/assign")
async def assign_page(
    page_id: uuid.UUID,
    request: Request,
    ctx=Depends(require_permission(Permission.ORG_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    body = await request.json()
    assigned_raw = body.get("assigned_user_id")
    if assigned_raw in (None, ""):
        page.assigned_user_id = None
    else:
        try:
            assigned = uuid.UUID(assigned_raw)
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid user id")
        from app.organizations.models import Membership
        from sqlalchemy import select as _sel

        member = (
            await db.execute(
                _sel(Membership).where(
                    Membership.user_id == assigned,
                    Membership.organization_id == ctx.organization.id,
                    Membership.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if member is None:
            raise HTTPException(status_code=422, detail="User is not a member of this organization")
        page.assigned_user_id = assigned
    await db.flush()
    await record_audit(
        db, "page.assigned", "social_page",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(page.id),
        context={"assigned": assigned_raw},
    )
    return {"id": str(page.id), "assigned_user_id": str(page.assigned_user_id) if page.assigned_user_id else None}


@router.delete("/{page_id}/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_page(
    page_id: uuid.UUID,
    ctx=Depends(require_permission(Permission.PAGE_DISCONNECT)),
    db: AsyncSession = Depends(get_db),
) -> None:
    page = await db.get(SocialPage, page_id)
    if page is None or page.organization_id != ctx.organization.id:
        raise HTTPException(status_code=404, detail="Page not found")
    page.status = AccountStatus.REVOKED
    page.is_selected = False
    page.last_reauth_check = datetime.now(UTC)
    await record_audit(
        db, "page.disconnected", "social_page",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        resource_id=str(page.id),
    )


@router.get("/dashboard/summaries")
async def page_summary(ctx=Depends(get_org_context), db: AsyncSession = Depends(get_db)) -> dict:
    total = await db.scalar(
        select(func.count(SocialPage.id)).where(
            SocialPage.organization_id == ctx.organization.id,
            SocialPage.status == AccountStatus.ACTIVE,
        )
    )
    return {"active_pages": int(total or 0), "platform": "facebook"}
