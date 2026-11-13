"""Publishing pipeline (M7).

publish_slot: for a QUEUED schedule slot:
  1. Skip if already published externally (idempotency).
  2. Decrypt the page access token.
  3. For image posts: publish via /{page-id}/photos (message included).
  4. Text posts: POST /{page-id}/feed.
  5. Record external post id; mark PUBLISHED. Typed failures either
     FAIL (auth/permission/hard) or RETRY with exponential backoff.
The worker runs these steps on raw AsyncConnections (no ORM identity map),
so state is read and written through explicit column selects only.
"""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.content.models import ContentStatus
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.integrations.meta.client import (
    GraphClient,
    MetaAuthError,
    MetaError,
    MetaPermissionError,
    MetaRateLimitError,
)
from app.social_accounts.models import AccountStatus, OAuthToken, OAuthTokenPurpose, SocialPage
from app.worker import celery_app
import app.workflows.models as wf

log = get_logger(__name__)


class TransientPublishError(Exception):
    """Internal signal to Celery: retry this slot with backoff."""


def _engine():
    return create_async_engine(settings.DATABASE_URL, poolclass=NullPool)


async def _load_state(schedule_id: str):
    """Return slot fields + content fields + page fields (plain rows)."""
    from app.content.models import GeneratedContent

    engine = _engine()
    try:
        async with engine.begin() as conn:
            slot = (
                await conn.execute(
                    select(
                        wf.ScheduleSlot.id,
                        wf.ScheduleSlot.organization_id,
                        wf.ScheduleSlot.content_id,
                        wf.ScheduleSlot.page_id,
                        wf.ScheduleSlot.status,
                        wf.ScheduleSlot.scheduled_at,
                        wf.ScheduleSlot.failure_reason,
                        wf.ScheduleSlot.published_external_post_id,
                    ).where(wf.ScheduleSlot.id == schedule_id)
                )
            ).first()
            if slot is None:
                return None
            content = (
                await conn.execute(
                    select(
                        GeneratedContent.id,
                        GeneratedContent.body,
                        GeneratedContent.hashtags,
                        GeneratedContent.media_asset_ids,
                        GeneratedContent.generation_meta,
                        GeneratedContent.status,
                    ).where(GeneratedContent.id == slot.content_id)
                )
            ).first()
            page = (
                await conn.execute(
                    select(
                        SocialPage.id,
                        SocialPage.external_page_id,
                        SocialPage.account_id,
                        SocialPage.status,
                    ).where(SocialPage.id == slot.page_id)
                )
            ).first()
            return slot, content, page
    finally:
        await engine.dispose()


async def _page_token(page) -> str:
    engine = _engine()
    try:
        async with engine.begin() as conn:
            row = (
                await conn.execute(
                    select(OAuthToken.encrypted_token)
                    .where(
                        OAuthToken.social_page_id == page.id,
                        OAuthToken.purpose == OAuthTokenPurpose.PAGE_TOKEN,
                    )
                    .order_by(OAuthToken.id.desc())
                    .limit(1)
                )
            ).first()
            if row is None:
                row = (
                    await conn.execute(
                        select(OAuthToken.encrypted_token)
                        .where(OAuthToken.social_account_id == page.account_id)
                        .order_by(OAuthToken.id.desc())
                        .limit(1)
                    )
                ).first()
            if row is None:
                raise MetaAuthError("no stored token for this page (reconnect required)")
            return decrypt_secret(row.encrypted_token)
    finally:
        await engine.dispose()


def _caption_with_hashtags(content) -> str:
    message = content.body or ""
    tags = [str(t) if str(t).startswith("#") else f"#{t}" for t in (content.hashtags or [])]
    if tags:
        message = (message + "\n\n" + " ".join(tags[:12])).strip()
    return message


async def _attempt_publish(slot, content, page) -> tuple[str, str | None]:
    """Publish via Graph; return (external_post_id, external_media_id|None)."""
    token = await _page_token(page)
    message = _caption_with_hashtags(content)

    media_ids = []
    try:
        media_ids = list(content.media_asset_ids or [])
    except (TypeError, AttributeError):
        media_ids = []

    if media_ids:
        asset_id = media_ids[0]
        if isinstance(asset_id, dict):
            asset_id = asset_id.get("id")
        stored = (
            (content.generation_meta or {}).get("publishing") or {}
        ).get("external_media_id")
        from app.media.models import MediaAsset
        from app.media.storage import get_storage

        engine = _engine()
        try:
            async with engine.begin() as conn:
                row = (
                    await conn.execute(
                        select(MediaAsset.storage_key).where(MediaAsset.id == str(asset_id))
                    )
                ).first()
        finally:
            await engine.dispose()
        if row is not None and row.storage_key and not stored:
            storage = get_storage()
            data, content_type = await storage.open(row.storage_key, slot.organization_id)
            filename = row.storage_key.rsplit("-", 1)[-1] or "image.jpg"
            async with GraphClient(token) as client:
                body = await client.post(
                    f"{page.external_page_id}/photos",
                    data={"published": "true", "message": message[:2200]},
                    files=[("source", (filename, data, content_type))],
                )
            post_id = str(body.get("post_id") or body.get("id"))
            media_id = str(body.get("id") or "")
            return post_id, (media_id or None)

    async with GraphClient(token) as client:
        body = await client.post(
            f"{page.external_page_id}/feed",
            data={"message": message[:63206]},
        )
    return str(body.get("post_id") or body.get("id")), None


async def _finalize(
    schedule_id: str,
    content_id,
    external_post_id: str,
    external_media_id: str | None,
    verification: dict | None = None,
) -> dict:
    from app.content.models import GeneratedContent

    engine = _engine()
    try:
        async with engine.begin() as conn:
            row = (
                await conn.execute(
                    select(
                        wf.ScheduleSlot.id,
                        wf.ScheduleSlot.status,
                        wf.ScheduleSlot.published_external_post_id,
                    ).where(wf.ScheduleSlot.id == schedule_id)
                )
            ).first()
            if row is None:
                return {"detail": "slot missing at finalize", "ok": False}
            if row.status == wf.ScheduleStatus.PUBLISHED and row.published_external_post_id:
                return {"detail": "already published concurrently (idempotent)", "ok": True}
            await conn.execute(
                update(wf.ScheduleSlot)
                .where(wf.ScheduleSlot.id == schedule_id)
                .values(
                    status=wf.ScheduleStatus.PUBLISHED,
                    published_external_post_id=external_post_id,
                    published_at=datetime.now(UTC),
                    failure_reason=None,
                )
            )
            content_row = (
                await conn.execute(
                    select(GeneratedContent.generation_meta).where(GeneratedContent.id == content_id)
                )
            ).first()
            meta = dict(content_row.generation_meta or {})
            publishing = dict(meta.get("publishing") or {})
            publishing["external_post_id"] = external_post_id
            if external_media_id:
                publishing["external_media_id"] = external_media_id
            if verification is not None:
                publishing["verification"] = verification
            meta["publishing"] = publishing
            await conn.execute(
                update(GeneratedContent)
                .where(GeneratedContent.id == content_id)
                .values(status=ContentStatus.PUBLISHED, generation_meta=meta)
            )
        return {"detail": "published", "ok": True, "external_post_id": external_post_id}
    finally:
        await engine.dispose()


async def _mark_failure(schedule_id: str, reason: str, *, retryable: bool) -> dict:
    engine = _engine()
    try:
        async with engine.begin() as conn:
            row = (
                await conn.execute(select(wf.ScheduleSlot.id).where(wf.ScheduleSlot.id == schedule_id))
            ).first()
            if row is None:
                return {"detail": "slot not found", "ok": False}
            values = {"failure_reason": reason}
            if not retryable:
                values["status"] = wf.ScheduleStatus.FAILED
            await conn.execute(
                update(wf.ScheduleSlot).where(wf.ScheduleSlot.id == schedule_id).values(**values)
            )
        return {"detail": reason, "ok": False}
    finally:
        await engine.dispose()


async def _mark_page_recheck(page_id, account_id) -> None:
    from app.social_accounts.models import SocialAccount

    engine = _engine()
    try:
        async with engine.begin() as conn:
            await conn.execute(
                update(SocialPage).where(SocialPage.id == page_id).values(status=AccountStatus.EXPIRED)
            )
            if account_id is not None:
                await conn.execute(
                    update(SocialAccount)
                    .where(SocialAccount.id == account_id)
                    .values(status=AccountStatus.EXPIRED)
                )
    finally:
        await engine.dispose()


async def _flow(schedule_id: str) -> dict:
    state = await _load_state(schedule_id)
    if state is None:
        return {"detail": "schedule slot not found", "ok": False}
    slot, content, page = state

    if slot.status == wf.ScheduleStatus.PUBLISHED and slot.published_external_post_id:
        return {"detail": "already published (idempotent skip)", "ok": True}
    if slot.status == wf.ScheduleStatus.CANCELLED:
        return {"detail": "slot cancelled", "ok": False}
    if slot.status not in (wf.ScheduleStatus.QUEUED, wf.ScheduleStatus.FAILED):
        return {"detail": f"slot not publishable in status {slot.status.value}", "ok": False}
    if content is None or content.status in (ContentStatus.CANCELLED, ContentStatus.ARCHIVED):
        await _mark_failure(schedule_id, "content unavailable or cancelled", retryable=False)
        return {"detail": "content unavailable or cancelled", "ok": False}
    if page is None:
        await _mark_failure(schedule_id, "page unavailable", retryable=False)
        return {"detail": "page unavailable", "ok": False}

    try:
        external_post_id, external_media_id = await _attempt_publish(slot, content, page)
    except MetaAuthError as exc:
        await _mark_page_recheck(slot.page_id, page.account_id)
        await _mark_failure(schedule_id, f"auth failure ({exc.message}); reconnect page", retryable=False)
        return {"detail": f"auth failure: {exc.message}", "ok": False}
    except MetaPermissionError as exc:
        await _mark_failure(schedule_id, f"permission failure ({exc.message})", retryable=False)
        return {"detail": f"permission failure: {exc.message}", "ok": False}
    except MetaRateLimitError as exc:
        await _mark_failure(schedule_id, f"rate limited ({exc.message})", retryable=True)
        raise TransientPublishError(f"rate limited: {exc.message}")
    except MetaError as exc:
        if exc.retryable:
            await _mark_failure(schedule_id, f"transient ({exc.message})", retryable=True)
            raise TransientPublishError(f"transient: {exc.message}")
        await _mark_failure(schedule_id, f"publish rejected ({exc.message})", retryable=False)
        return {"detail": f"publish rejected: {exc.message}", "ok": False}

    verification = await _verify_published_post(page, external_post_id)
    return await _finalize(
        schedule_id, slot.content_id, external_post_id, external_media_id, verification
    )


async def _verify_published_post(page, external_post_id: str) -> dict | None:
    """Re-read the post from Graph to confirm it is actually live.

    Never blocks a successful publish: if the readback fails transiently the
    publish stays valid and is marked unverified for a later check.
    """
    try:
        token = await _page_token(page)
        async with GraphClient(token) as client:
            body = await client.get(
                external_post_id,
                params={"fields": "id,created_time,message"},
            )
        if str(body.get("id", "")) == external_post_id:
            return {"verified": True, "verified_at": datetime.now(UTC).isoformat()}
        return {"verified": False, "reason": "id mismatch on readback"}
    except Exception as exc:  # noqa: BLE001 - verification must not fail publishing
        return {"verified": False, "reason": f"readback unavailable ({type(exc).__name__})"}


@celery_app.task(
    name="publishing.publish_slot",
    bind=True,
    max_retries=3,
    autoretry_for=(TransientPublishError,),
    retry_backoff=60,
    retry_backoff_max=900,
    retry_jitter=False,
)
def publish_slot(self, schedule_id: str) -> dict:
    """Publish one scheduled slot; transient errors retry with backoff."""
    try:
        return asyncio.run(_flow(schedule_id))
    except TransientPublishError as exc:
        try:
            return self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            asyncio.run(_mark_failure(schedule_id, f"retries exhausted ({exc})", retryable=False))
            return {"detail": "retries exhausted", "ok": False}
