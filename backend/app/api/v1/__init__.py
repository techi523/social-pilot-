"""API v1 router aggregation."""

from fastapi import APIRouter

from app.auth.router import router as auth_router
from app.integrations.meta.router import router as meta_router, webhook_router
from app.organizations.router import router as organizations_router
from app.page_factory.router import router as page_factory_router
from app.social_accounts.router import router as pages_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(organizations_router)
api_router.include_router(meta_router)
api_router.include_router(webhook_router)
api_router.include_router(pages_router)
api_router.include_router(page_factory_router)
