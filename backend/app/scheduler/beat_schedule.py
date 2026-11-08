"""Periodic task schedule. Populated as milestones land."""

BEAT_SCHEDULE = {
    "worker-heartbeat": {
        "task": "maintenance.heartbeat",
        "schedule": 60.0,
    },
}
