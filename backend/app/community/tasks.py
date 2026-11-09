"""Community worker task: process un-ingested webhook events into the inbox."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.logging import get_logger
from app.worker import celery_app

log = get_logger(__name__)


async def _process_due() -> dict:
    from app.community.service import materialize_webhook_change
    from app.social_accounts.models import SocialPage, WebhookEvent

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    processed = 0
    errored = 0
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            rows = (
                await session.execute(
                    select(WebhookEvent)
                    .where(WebhookEvent.processed_at.is_(None))
                    .order_by(WebhookEvent.received_at.asc())
                    .limit(200)
                )
            ).scalars().all()
            for event in rows:
                try:
                    payload = event.payload or {}
                    page_id_str = str(payload.get("page_id") or "")
                    if not page_id_str:
                        event.processed_at = event.received_at
                        event.processing_error = "missing page id"
                        continue
                    pages = (
                        await session.execute(
                            select(SocialPage).where(SocialPage.external_page_id == page_id_str)
                        )
                    ).scalars().all()
                    if not pages:
                        event.processed_at = event.received_at
                        event.processing_error = f"page {page_id_str} not connected"
                        continue
                    # A Facebook page may be connected by multiple orgs; fan out to each
                    ask_materialized = False
                    for page in pages:
                        result = await materialize_webhook_change(
                            session,
                            organization_id=page.organization_id,
                            page_id=page.id,
                            field=str(payload.get("field") or ""),
                            value=payload.get("value") or {},
                        )
                        ask_materialized = ask_materialized or result.get("materialized", False)
                    event.processed_at = event.processed_at or event.received_at
                    event.processing_error = None
                    processed += 1
                    if ask_materialized:
                        await session.flush()
                except Exception as exc:
                    errored += 1
                    log.warning("community materialize failed for event %s: %s", event.id, exc)
                    event.processing_error = str(exc)[:400]
            await session.commit()
        return {"processed": processed, "errored": errored}
    finally:
        await engine.dispose()


@celery_app.task(name="community.process_webhook_events")
def process_webhook_events() -> dict:
    try:
        return asyncio.run(_process_due())
    except Exception as exc:
        log.error("community.process_webhook_events failed: %s", exc)
        return {"processed": 0, "errored": 1}
