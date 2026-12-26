"""SocialPilot AI — FastAPI application entrypoint.

Application factory keeps the app importable in workers, tests, and
scripts without side effects from import-time initialisation.
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.api.v1.health import router as health_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger("socialpilot")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings_guard = Path(".env")
    logger.info(
        "starting %s env=%s debug=%s grp_api=%s",
        settings.APP_NAME,
        settings.APP_ENV,
        settings.APP_DEBUG,
        settings.META_GRAPH_API_VERSION,
    )
    if settings.APP_ENV == "production" and not settings.SECURE_COOKIES:
        logger.warning("production running with SECURE_COOKIES=false — set SECURE_COOKIES=true")
    yield
    logger.info("shutdown complete")
    if not settings_guard.exists():
        # Only informational - dev convenience
        logger.info("note: no local .env file; using environment variables")


def error_payload(code: str, detail: str, request_id: str | None = None) -> dict:
    payload = {"error": {"code": code, "detail": detail}}
    if request_id:
        payload["error"]["request_id"] = request_id
    return payload


def create_app() -> FastAPI:
    if settings.SENTRY_DSN:
        try:
            import sentry_sdk

            sentry_sdk.init(
                dsn=settings.SENTRY_DSN,
                environment=settings.APP_ENV,
                send_default_pii=False,
            )
            logger.info("sentry error reporting initialised")
        except Exception:  # pragma: no cover - observability must never block startup
            logger.warning("failed to initialise sentry_sdk; continuing without it")

    app = FastAPI(
        title=settings.APP_NAME,
        description=(
            "AI-powered social media management platform. Primary platform: "
            "Facebook Pages. Endpoints are organised by module under /api/v1."
        ),
        version="1.0.0-alpha.1",
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        openapi_url="/openapi.json" if settings.APP_ENV != "production" else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id", "X-Organization-Id"],
        max_age=600,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.API_PREFIX)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=jsonable_encoder(
                {"error": {"code": "validation_failed", "detail": exc.errors()}}
            ),
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request, exc: Exception):
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "detail": "Internal server error"}},
        )

    return app


app = create_app()
