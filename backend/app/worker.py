"""
Celery application for SocialPilot AI background processing.

Tasks: scheduled publishing, AI generation, comment sync, analytics sync,
token checks, notifications, maintenance.
"""

import logging

from celery import Celery
from celery.signals import setup_logging

from app.core.config import settings

logger = logging.getLogger("socialpilot.worker")


@setup_logging.connect
def _configure_signal_logging(**_kwargs):
    from app.core.logging import configure_logging

    configure_logging()


celery_app = Celery(
    "socialpilot",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.maintenance",
        "app.tasks.publishing",
        "app.tasks.ai",
        "app.tasks.analytics",
        "app.tasks.notifications",
        "app.tasks.engagement",
        "app.tasks.tokens",
        # Task modules that carry the real implementations (the app.tasks.*
        # counterparts are placeholder stubs for later milestones).
        "app.publishing.service",
        "app.content.tasks",
        "app.community.tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
    task_default_retry_delay=30,
    task_default_max_retries=5,
)


try:
    from app.scheduler.beat_schedule import BEAT_SCHEDULE as _BEAT_SCHEDULE

    celery_app.conf.beat_schedule = _BEAT_SCHEDULE
    celery_app.conf.beat_schedule_initialised = True
except Exception as exc:
    logger.warning("beat schedule import failed: %s", exc)
    celery_app.conf.beat_schedule = {}
