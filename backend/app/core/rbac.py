"""Role-based access control.

Permission model: each membership carries exactly one role; roles map to
permission sets. Routers protect endpoints with require_permissions().
Authorization is enforced server-side on every request; frontend checks
are cosmetic only.
"""

from enum import StrEnum


class Permission(StrEnum):
    # Content
    CONTENT_CREATE = "content.create"
    CONTENT_EDIT_ANY = "content.edit_any"
    CONTENT_SUBMIT_APPROVAL = "content.submit_approval"
    CONTENT_APPROVE = "content.approve"
    # Publishing
    PUBLISH_SCHEDULE = "publish.schedule"
    PUBLISH_NOW = "publish.now"
    PUBLISH_CANCEL = "publish.cancel"
    # Pages
    PAGE_CONNECT = "page.connect"
    PAGE_DISCONNECT = "page.disconnect"
    PAGE_EDIT = "page.edit"
    PAGE_VIEW = "page.view"
    # Community / engagement
    INBOX_VIEW = "inbox.view"
    INBOX_REPLY = "inbox.reply"
    INBOX_MODERATE = "inbox.moderate"
    AUTOMATION_MANAGE = "automation.manage"
    # Analytics & growth
    ANALYTICS_VIEW = "analytics.view"
    REPORTS_GENERATE = "reports.generate"
    # Organization
    ORG_VIEW = "org.view"
    ORG_MANAGE = "org.manage"
    MEMBER_MANAGE = "member.manage"
    MEMBER_VIEW = "member.view"
    BILLING_MANAGE = "billing.manage"
    # Platform level
    PLATFORM_ADMIN = "platform.admin"


_ROLE_PERMISSIONS: dict[str, set[Permission]] = {
    "owner": {p for p in Permission},
    "admin": {
        Permission.CONTENT_CREATE, Permission.CONTENT_EDIT_ANY,
        Permission.CONTENT_SUBMIT_APPROVAL, Permission.CONTENT_APPROVE,
        Permission.PUBLISH_SCHEDULE, Permission.PUBLISH_NOW, Permission.PUBLISH_CANCEL,
        Permission.PAGE_CONNECT, Permission.PAGE_DISCONNECT, Permission.PAGE_EDIT, Permission.PAGE_VIEW,
        Permission.INBOX_VIEW, Permission.INBOX_REPLY, Permission.INBOX_MODERATE,
        Permission.AUTOMATION_MANAGE,
        Permission.ANALYTICS_VIEW, Permission.REPORTS_GENERATE,
        Permission.ORG_VIEW, Permission.ORG_MANAGE,
        Permission.MEMBER_MANAGE, Permission.MEMBER_VIEW,
    },
    "manager": {
        Permission.CONTENT_CREATE, Permission.CONTENT_EDIT_ANY,
        Permission.CONTENT_SUBMIT_APPROVAL, Permission.CONTENT_APPROVE,
        Permission.PUBLISH_SCHEDULE, Permission.PUBLISH_NOW, Permission.PUBLISH_CANCEL,
        Permission.PAGE_EDIT, Permission.PAGE_VIEW,
        Permission.INBOX_VIEW, Permission.INBOX_REPLY, Permission.INBOX_MODERATE,
        Permission.AUTOMATION_MANAGE,
        Permission.ANALYTICS_VIEW, Permission.REPORTS_GENERATE,
        Permission.ORG_VIEW, Permission.MEMBER_VIEW,
    },
    "content_creator": {
        Permission.CONTENT_CREATE,
        Permission.CONTENT_SUBMIT_APPROVAL,
        Permission.PAGE_VIEW,
        Permission.INBOX_VIEW,
        Permission.ORG_VIEW, Permission.MEMBER_VIEW,
    },
    "approver": {
        Permission.CONTENT_APPROVE,
        Permission.INBOX_VIEW, Permission.INBOX_REPLY,
        Permission.PAGE_VIEW,
        Permission.ANALYTICS_VIEW,
        Permission.ORG_VIEW, Permission.MEMBER_VIEW,
    },
    "analyst": {
        Permission.ANALYTICS_VIEW, Permission.REPORTS_GENERATE,
        Permission.PAGE_VIEW, Permission.ORG_VIEW, Permission.MEMBER_VIEW,
        Permission.INBOX_VIEW,
    },
    "viewer": {
        Permission.PAGE_VIEW, Permission.ORG_VIEW, Permission.MEMBER_VIEW,
        Permission.ANALYTICS_VIEW, Permission.INBOX_VIEW,
    },
    "super_admin": {p for p in Permission} | {Permission.PLATFORM_ADMIN},
}


def role_permissions(role: str) -> set[Permission]:
    try:
        return _ROLE_PERMISSIONS[role]
    except KeyError as exc:
        raise ValueError(f"unknown role: {role}") from exc


def has_permission(role: str, required: Permission) -> bool:
    return required in role_permissions(role)


def has_any_permission(role: str, required: set[Permission]) -> bool:
    if not required:
        return True
    return bool(required & role_permissions(role))


def has_all_permissions(role: str, required: set[Permission]) -> bool:
    if not required:
        return True
    return required <= role_permissions(role)
