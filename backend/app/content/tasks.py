"""Scheduler tick: promotes due slots to QUEUED for the publishing worker.

The actual Facebook publish happens in M7's publishing task; this beat
task is the first half of the pipeline and is exercised end-to-end here.
"""

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.logging import get_logger
from app.worker import celery_app

log = get_logger(__name__)


async def _promote_due() -> dict:
    import app.workflows.models as wf  # noqa: F401 - ensure tables registered

    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    now = datetime.now(UTC)
    try:
        async with engine.begin() as conn:
            due = (
                await conn.execute(
                    select(wf.ScheduleSlot.id)
                    .where(wf.ScheduleSlot.status == wf.ScheduleStatus.SCHEDULED)
                    .where(wf.ScheduleSlot.scheduled_at <= now)
                    .limit(100)
                )
            ).scalars().all()
            if due:
                await conn.execute(
                    update(wf.ScheduleSlot)
                    .where(wf.ScheduleSlot.id.in_(due))
                    .values(status=wf.ScheduleStatus.QUEUED)
                )
        if due:
            from app.worker import celery_app

            for slot_id in due:
                celery_app.send_task("publishing.publish_slot", args=[str(slot_id)])
        return {"queued": len(due), "checked_at": now.isoformat()}
    finally:
        await engine.dispose()


@celery_app.task(name="content.schedule_tick")
def schedule_tick() -> dict:
    try:
        result = asyncio.run(_promote_due())
    except Exception as exc:
        log.warning("schedule tick failed: %s", exc)
        return {"queued": 0, "errored": True}
    return result
