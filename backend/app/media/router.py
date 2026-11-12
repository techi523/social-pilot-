"""Media endpoints: /api/v1/media (upload, list, serve files)."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_permission
from app.core.audit import record_audit
from app.core.db import get_db
from app.core.rbac import Permission
from app.core.rate_limit import enforce_rate_limit
from app.media.image_service import (
    ImageGenerationError,
    ImageNotConfigured,
    generate_and_store,
    image_status,
)
from app.media.models import MediaKind, MediaAsset, MediaStatus
from app.media.storage import MediaStorageError, get_storage

router = APIRouter(prefix="/media", tags=["media"])


class ImageGenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=3, max_length=1000)
    size: str = Field(default="1024x1024", max_length=16)
    n: int = Field(default=1, ge=1, le=4)
    page_id: uuid.UUID | None = None


def _serialize(asset: MediaAsset) -> dict:
    return {
        "id": str(asset.id),
        "organization_id": str(asset.organization_id),
        "page_id": str(asset.page_id) if asset.page_id else None,
        "kind": asset.kind.value,
        "status": asset.status.value,
        "provider": asset.provider,
        "prompt": asset.prompt,
        "storage_key": asset.storage_key,
        "url": f"media/files/{asset.storage_key}" if asset.storage_key else None,
        "content_type": asset.content_type,
        "size_bytes": asset.size_bytes,
        "width": asset.width,
        "height": asset.height,
        "checksum": asset.checksum,
        "error_message": asset.error_message,
        "created_at": asset.created_at.isoformat(),
    }


@router.post("/generate")
async def generate(
    body: ImageGenRequest,
    request: Request,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="media-generate", limit=20, window_seconds=60)
    try:
        items = await generate_and_store(
            db,
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            page_id=body.page_id,
            prompt=body.prompt,
            size=body.size,
            n=body.n,
        )
    except ImageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ImageGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    from app.media.models import MediaAsset as MA

    assets = []
    for item in items:
        asset = MA(
            organization_id=ctx.organization.id,
            page_id=body.page_id,
            created_by=ctx.user.id,
            kind=MediaKind.GENERATED,
            status=MediaStatus.READY,
            provider=item["provider"],
            prompt=item["prompt"],
            generation_params={"size": body.size, "n": body.n, "model": item["model"]},
            storage_key=item["storage_key"],
            content_type=item["content_type"],
            size_bytes=item["size_bytes"],
            width=item["width"],
            height=item["height"],
            checksum=item["checksum"],
        )
        db.add(asset)
        await db.flush()
        assets.append(_serialize(asset))
    status_info = image_status()
    return {"items": assets, "image_status": status_info}


@router.post("/upload")
async def upload(
    file: UploadFile,
    request: Request,
    ctx=Depends(require_permission(Permission.CONTENT_CREATE)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await enforce_rate_limit(request, bucket="media-upload", limit=30, window_seconds=60)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="empty file")
    content_type = file.content_type or ""
    storage = get_storage()
    try:
        stored = await storage.put(
            organization_id=ctx.organization.id,
            filename=file.filename or "upload.bin",
            content_type=content_type,
            data=data,
        )
    except MediaStorageError as exc:
        raise HTTPException(status_code=415, detail=str(exc))

    import hashlib

    asset = MediaAsset(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        kind=MediaKind.UPLOADED,
        status=MediaStatus.READY,
        provider="upload",
        prompt=None,
        storage_key=stored["storage_key"],
        content_type=content_type,
        size_bytes=len(data),
        checksum=hashlib.sha256(data).hexdigest()[:32],
    )
    db.add(asset)
    await db.flush()
    await record_audit(
        db, "media.uploaded", "media_asset", organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id, resource_id=str(asset.id),
        context={"storage_key": stored["storage_key"], "bytes": len(data)},
    )
    return _serialize(asset)


@router.get("")
async def list_media(
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
    kind: MediaKind | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    q = select(MediaAsset).where(
        MediaAsset.organization_id == ctx.organization.id, MediaAsset.deleted_at.is_(None)
    )
    count_q = select(func.count(MediaAsset.id)).where(
        MediaAsset.organization_id == ctx.organization.id, MediaAsset.deleted_at.is_(None)
    )
    if kind:
        q = q.where(MediaAsset.kind == kind)
        count_q = count_q.where(MediaAsset.kind == kind)
    total = await db.scalar(count_q)
    rows = (
        (await db.execute(q.order_by(MediaAsset.created_at.desc()).limit(limit).offset(offset)))
        .scalars().all()
    )
    return {"total": int(total or 0), "limit": limit, "offset": offset, "items": [_serialize(a) for a in rows]}


@router.get("/files/{storage_key}")
async def serve_media_file(
    storage_key: str,
    ctx=Depends(require_permission(Permission.PAGE_VIEW)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Serve a stored file. Requires a valid user token + org context; the
    object is scoped to the caller's organization (no URL-level org disclosure)."""
    storage = get_storage()
    try:
        data, content_type = await storage.open(storage_key, ctx.organization.id)
    except MediaStorageError as exc:
        if str(exc) == "not found":
            raise HTTPException(status_code=404, detail="File not found")
        raise HTTPException(status_code=400, detail=str(exc))
    return Response(content=data, media_type=content_type)
