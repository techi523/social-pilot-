"""Model registry — importing this module registers all tables with
Base.metadata (required before Alembic autograding or create_all)."""

from app.core.audit import AuditLog
from app.organizations.models import (
    EmailToken,
    Invitation,
    Membership,
    Organization,
)
from app.users.models import User

__all__ = [
    "AuditLog",
    "EmailToken",
    "Invitation",
    "Membership",
    "Organization",
    "User",
]

base_metadata_registry = True
