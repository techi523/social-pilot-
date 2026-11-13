"""Regression: the Celery worker must register every task the app dispatches.

Root cause of a P0: worker.py only imported placeholder app.tasks.* stubs, so
real tasks (publishing, content tick, community ingest) arrived as
'unregistered task of type' errors and scheduled posts would never execute.
"""


def test_worker_registers_critical_tasks():
    from app.worker import celery_app

    # Celery loads include modules lazily at worker start; do the same here.
    celery_app.loader.import_default_modules()
    registered = set(celery_app.tasks)
    for required in (
        "maintenance.heartbeat",
        "content.schedule_tick",
        "publishing.publish_slot",
        "community.process_webhook_events",
    ):
        assert required in registered, (
            f"worker does not register required task {required!r}; "
            "add its module to celery_app include in app/worker.py"
        )
