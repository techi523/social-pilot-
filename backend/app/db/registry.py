"""Model registry — importing this module registers all tables with
Base.metadata (required before Alembic autograding or create_all)."""

from app.ads.models import (
    AdvertisingAccount,
    AdvertisingAdSet,
    AdvertisingApprovalRecord,
    AdvertisingBudgetLimit,
    AdvertisingCampaign,
    AdvertisingCreative,
)
from app.analytics.models import GrowthRecommendation, MetricSnapshot
from app.community.models import InboxConversation, InboxFAQBinding, InboxMessage
from app.content.models import AIUsage, GeneratedContent
from app.core.audit import AuditLog
from app.media.models import MediaAsset
from app.workflows.models import ApprovalHistory, Campaign, ScheduleSlot
from app.page_factory.models import PageCreationRequest
from app.social_accounts.models import (
    OAuthToken,
    SocialAccount,
    SocialPage,
    WebhookEvent,
)
from app.telegram.models import TelegramBinding, TelegramLinkCode
from app.hyperlocal.models import (
    CampaignConversionEvent,
    CampaignLocation,
    GeographicCampaignMetric,
    LocalLead,
    LocationContentStrategy,
    LocationProfile,
    PageServiceArea,
)
from app.organizations.models import (
    EmailToken,
    Invitation,
    Membership,
    Organization,
)
from app.users.models import User

__all__ = [
    "AIUsage",
    "AdvertisingAccount",
    "AdvertisingAdSet",
    "AdvertisingApprovalRecord",
    "AdvertisingBudgetLimit",
    "AdvertisingCampaign",
    "AdvertisingCreative",
    "ApprovalHistory",
    "AuditLog",
    "Campaign",
    "CampaignConversionEvent",
    "CampaignLocation",
    "EmailToken",
    "GeneratedContent",
    "GeographicCampaignMetric",
    "GrowthRecommendation",
    "InboxConversation",
    "InboxFAQBinding",
    "InboxMessage",
    "Invitation",
    "LocalLead",
    "LocationContentStrategy",
    "LocationProfile",
    "MediaAsset",
    "Membership",
    "MetricSnapshot",
    "OAuthToken",
    "Organization",
    "PageCreationRequest",
    "PageServiceArea",
    "ScheduleSlot",
    "SocialAccount",
    "SocialPage",
    "TelegramBinding",
    "TelegramLinkCode",
    "User",
    "WebhookEvent",
]

base_metadata_registry = True
