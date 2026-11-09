"""Approval workflow service logic shared by the router and future tasks."""

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.models import ContentKind, ContentStatus, GeneratedContent
from app.core.audit import record_audit
from app.core.rbac import Permission
from app.workflows.models import ApprovalAction, ApprovalHistory


async def _load_content(db: AsyncSession, content_id: uuid.UUID, org_id: uuid.UUID) -> GeneratedContent:
    from sqlalchemy import select

    res = await db.execute(
        select(GeneratedContent).where(
            GeneratedContent.id == content_id,
            GeneratedContent.organization_id == org_id,
            GeneratedContent.deleted_at.is_(None),
        )
    )
    content = res.scalar_one_or_none()
    if content is None:
        raise HTTPException(status_code=404, detail="Content not found")
    return content


async def record_action(
    db: AsyncSession,
    *,
    organization_id,
    content_id,
    actor_user_id,
    action: ApprovalAction,
    note: str | None = None,
) -> ApprovalHistory:
    entry = ApprovalHistory(
        organization_id=organization_id,
        content_id=content_id,
        actor_user_id=actor_user_id,
        action=action,
        note=note,
    )
    db.add(entry)
    await db.flush()
    return entry


def _now() -> datetime:
    return datetime.now(UTC)


async def submit_for_approval(
    db, *, ctx, permission_ok: bool, content_id: uuid.UUID, note: str | None
) -> GeneratedContent:
    content = await _load_content(db, content_id, ctx.organization.id)
    if not permission_ok:
        raise HTTPException(status_code=403, detail="Missing permission: content.submit_approval")
    if content.status not in (ContentStatus.DRAFT, ContentStatus.CHANGES_REQUESTED, ContentStatus.REJECTED):
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} cannot be submitted for approval"
        )
    content.status = ContentStatus.PENDING_APPROVAL
    await record_action(
        db, organization_id=ctx.organization.id, content_id=content.id,
        actor_user_id=ctx.user.id, action=ApprovalAction.SUBMITTED, note=note,
    )
    await record_audit(
        db, "content.submitted_for_approval", "generated_content",
        organization_id=ctx.organization.id, actor_user_id=ctx.user.id,
        resource_id=str(content.id),
    )
    return content


async def approve(
    db, *, ctx, content_id: uuid.UUID, note: str | None
) -> GeneratedContent:
    if not ctx.can(Permission.CONTENT_APPROVE):
        raise HTTPException(status_code=403, detail="Missing permission: content.approve")
    content = await _load_content(db, content_id, ctx.organization.id)
    if content.author_user_id and content.author_user_id == ctx.user.id:
        raise HTTPException(status_code=409, detail="Self-approval is not allowed")
    if content.kind != ContentKind.POST:
        raise HTTPException(status_code=409, detail="Only posts flow through approvals")
    if content.status != ContentStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} cannot be approved; it must be pending approval"
        )
    content.status = ContentStatus.APPROVED
    await record_action(
        db, organization_id=ctx.organization.id, content_id=content.id,
        actor_user_id=ctx.user.id, action=ApprovalAction.APPROVED, note=note,
    )
    await record_audit(
        db, "content.approved", "generated_content",
        organization_id=ctx.organization.id, actor_user_id=ctx.user.id, resource_id=str(content.id),
    )
    return content


async def reject(
    db, *, ctx, content_id: uuid.UUID, note: str
) -> GeneratedContent:
    if not ctx.can(Permission.CONTENT_APPROVE):
        raise HTTPException(status_code=403, detail="Missing permission: content.approve")
    if not note or len(note.strip()) < 3:
        raise HTTPException(status_code=422, detail="A rejection reason is required")
    content = await _load_content(db, content_id, ctx.organization.id)
    if content.status != ContentStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} cannot be rejected"
        )
    content.status = ContentStatus.REJECTED
    await record_action(
        db, organization_id=ctx.organization.id, content_id=content.id,
        actor_user_id=ctx.user.id, action=ApprovalAction.REJECTED, note=note.strip(),
    )
    await record_audit(
        db, "content.rejected", "generated_content",
        organization_id=ctx.organization.id, actor_user_id=ctx.user.id, resource_id=str(content.id),
    )
    return content


async def request_changes(
    db, *, ctx, content_id: uuid.UUID, note: str
) -> GeneratedContent:
    if not ctx.can(Permission.CONTENT_APPROVE):
        raise HTTPException(status_code=403, detail="Missing permission: content.approve")
    if not note or len(note.strip()) < 3:
        raise HTTPException(status_code=422, detail="Describe the requested changes")
    content = await _load_content(db, content_id, ctx.organization.id)
    if content.status != ContentStatus.PENDING_APPROVAL:
        raise HTTPException(
            status_code=409, detail=f"Content in status {content.status.value} cannot receive change requests"
        )
    content.status = ContentStatus.CHANGES_REQUESTED
    await record_action(
        db, organization_id=ctx.organization.id, content_id=content.id,
        actor_user_id=ctx.user.id, action=ApprovalAction.CHANGES_REQUESTED, note=note.strip(),
    )
    await record_audit(
        db, "content.changes_requested", "generated_content",
        organization_id=ctx.organization.id, actor_user_id=ctx.user.id, resource_id=str(content.id),
    )
    return content
