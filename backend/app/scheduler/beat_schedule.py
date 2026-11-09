"""Periodic task schedule. Populated as milestones land."""

BEAT_SCHEDULE = {
    "worker-heartbeat": {
        "task": "maintenance.heartbeat",
        "schedule": 60.0,
    },
    "publish-schedule-tick": {
        "task": "content.schedule_tick",
        "schedule": 30.0,
    },
}
