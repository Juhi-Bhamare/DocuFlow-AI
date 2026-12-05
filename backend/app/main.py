# DOCUFLOW AI - FASTAPI APPLICATION

from contextlib import asynccontextmanager
from collections.abc import Callable
from typing import Literal

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .services.api_config import (
    APISettings,
    load_api_settings
)

from .services.database_connection import DatabaseConnection

from .services.file_storage import FileStorageService

from .services.api_errors import register_exception_handlers

from .services.request_tracking import register_request_tracking

from .services.api_logging import APILoggingMiddleware

from .services.upload_limits import UploadSizeLimitMiddleware

from .document_routes import router as document_router


# ==========================================
# 1. APPLICATION DESCRIPTION
# ==========================================

APP_DESCRIPTION = """
DocuFlow AI is a local AI-powered document processing platform.

Core capabilities:

- Invoice and receipt classification
- Structured financial data extraction
- Digital and scanned PDF processing
- Optical character recognition (OCR)
- Financial validation
- Multi-level duplicate detection
- PostgreSQL-backed document persistence
- Human review requirements

The application is currently under development.
"""


# ==========================================
# 2. RESPONSE MODELS
# ==========================================

class ApplicationResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    application: str
    version: str
    status: Literal["running"] = "running"
    documentation: str = "/docs"


class LivenessResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    status: Literal["alive"] = "alive"


class ReadinessResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "not_ready"]
    database: Literal["available", "unavailable"]


# ==========================================
# 3. APPLICATION FACTORY
# ==========================================

def create_app(
    settings: APISettings | None = None,
    database_factory: Callable[
        [], DatabaseConnection
    ] | None = None,
    storage_factory: Callable[
        [], FileStorageService
    ] | None = None
) -> FastAPI:

    if settings is None:
        settings = load_api_settings()

    if database_factory is None:
        database_factory = DatabaseConnection

    if storage_factory is None:
        storage_factory = FileStorageService

    # ======================================
    # 4. APPLICATION LIFECYCLE
    # ======================================

    @asynccontextmanager
    async def lifespan(application: FastAPI):

        database = database_factory()

        application.state.database = database

        try:

            storage = storage_factory()

            application.state.storage = storage

            yield

        finally:

            try:
                database.dispose()

            finally:
                application.state.database = None
                application.state.storage = None

    # ======================================
    # 5. CREATE APPLICATION
    # ======================================

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=APP_DESCRIPTION,
        debug=settings.app_debug,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan
    )

    application.state.settings = settings

    application.state.database = None
    application.state.storage = None

    # ======================================
    # 6. ERROR HANDLING AND MIDDLEWARE
    # ======================================

    register_exception_handlers(application)

    application.add_middleware(
        UploadSizeLimitMiddleware
    )

    application.add_middleware(
        APILoggingMiddleware
    )

    register_request_tracking(application)

    # ======================================
    # 7. ROOT ENDPOINT
    # ======================================

    @application.get(
        "/",
        tags=["Application"],
        response_model=ApplicationResponse
    )
    def root() -> ApplicationResponse:

        """Return basic application information."""

        return ApplicationResponse(
            application=settings.app_name,
            version=settings.app_version,
            status="running",
            documentation="/docs"
        )

    # ======================================
    # 8. LIVENESS ENDPOINT
    # ======================================

    @application.get(
        f"{settings.api_prefix}/health/live",
        tags=["Health"],
        response_model=LivenessResponse
    )
    def liveness() -> LivenessResponse:

        """Check whether the API is responsive."""

        return LivenessResponse(status="alive")

    # ======================================
    # 9. READINESS ENDPOINT
    # ======================================

    @application.get(
        f"{settings.api_prefix}/health/ready",
        tags=["Health"],
        response_model=ReadinessResponse,
        responses={
            503: {
                "model": ReadinessResponse,
                "description": "Database service unavailable."
            }
        }
    )
    def readiness(
        request: Request,
        response: Response
    ) -> ReadinessResponse:

        """Check whether PostgreSQL is accessible."""

        database = getattr(
            request.app.state,
            "database",
            None
        )

        database_available = False

        if database is not None:

            try:

                with database.session_factory() as session:

                    result = session.execute(
                        text("SELECT 1")
                    ).scalar_one()

                database_available = result == 1

            except SQLAlchemyError:

                database_available = False

        if not database_available:

            response.status_code = 503

            return ReadinessResponse(
                status="not_ready",
                database="unavailable"
            )

        return ReadinessResponse(
            status="ready",
            database="available"
        )

    # ======================================
    # 10. REGISTER DOCUMENT ROUTES
    # ======================================

    application.include_router(
        document_router,
        prefix=settings.api_prefix
    )

    return application


# ==========================================
# 11. APPLICATION ENTRY POINT
# ==========================================

app = create_app()