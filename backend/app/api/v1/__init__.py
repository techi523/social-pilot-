from fastapi import APIRouter

from app.analytics.router import router as analytics_router
from app.auth.router import router as auth_router
from app.community.router import router as community_router
from app.content.router import router as content_router
from app.integrations.meta.router import router as meta_router, webhook_router as meta_webhooks
from app.media.router import router as media_router
from app.publishing.router import router as publishing_router
from app.organizations.router import router as organizations_router
from app.page_factory.router import router as page_factory_router
from app.social_accounts.router import router as pages_router
from app.telegram.router import router as telegram_router, webhook_router as telegram_webhooks
from app.workflows.router import approval_router, camps as campaigns_router, router as workflow_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(organizations_router)
router.include_router(meta_router)
router.include_router(pages_router)
router.include_router(meta_webhooks)
router.include_router(page_factory_router)
router.include_router(content_router)
router.include_router(media_router)
router.include_router(campaigns_router)
router.include_router(approval_router)
router.include_router(workflow_router)
router.include_router(publishing_router)
router.include_router(community_router)
router.include_router(analytics_router)
router.include_router(telegram_router)
router.include_router(telegram_webhooks)
from app.hyperlocal.router import router as hyperlocal_router
from app.ads.router import router as ads_router
router.include_router(hyperlocal_router)
router.include_router(ads_router)

api_router = router
