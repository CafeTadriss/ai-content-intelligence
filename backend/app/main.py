"""FastAPI application factory."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry import trace

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.db.session import engine
from app.mcp.server import mcp as mcp_server

logger = logging.getLogger(__name__)

# The MCP tools are served over Streamable HTTP at /mcp. Stateless mode keeps the
# endpoint simple to scale and avoids per-client session bookkeeping.
mcp_http_app = mcp_server.http_app(path="/", stateless_http=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "application_startup",
        extra={
            "extra_fields": {
                "environment": settings.environment,
                "llm_provider": settings.llm_provider,
                "discovery_provider": settings.discovery_provider,
            }
        },
    )
    if settings.llm_provider == "mock":
        logger.warning(
            "mock_llm_provider_enabled",
            extra={"extra_fields": {"message": "Mock LLM provider is active. Configure LLM_PROVIDER for production."}},
        )

    # OpenTelemetry (Phase 7): no-op unless OTEL_ENABLED or an OTLP endpoint is
    # configured. Setup is idempotent and must never block startup.
    telemetry_active = False
    try:
        from app.telemetry import setup_telemetry

        telemetry_active = setup_telemetry(settings)
    except Exception:
        logger.exception("telemetry_setup_failed")

    # Environment-based bootstrap of the first admin account. Idempotent: it
    # runs only when the env credentials are present, and AuthService.register
    # rejects duplicates. This closes the "auth on, zero users" chicken-and-egg
    # for fresh deployments that do not run the auth_cli manually.
    bootstrap_identity = settings.auth_bootstrap_admin_username or settings.auth_bootstrap_admin_email
    if settings.auth_enabled and bootstrap_identity and settings.auth_bootstrap_admin_password:
        try:
            from app.db.session import SessionLocal
            from app.models.enums import UserRole
            from app.services.auth import AuthService

            with SessionLocal() as db:
                service = AuthService(db, settings)
                identity = bootstrap_identity.strip().lower()
                username = identity.split("@", 1)[0] if "@" in identity else identity
                if service.get_by_username(username) is None:
                    service.register(
                        username=username,
                        email=identity if "@" in identity else None,
                        password=settings.auth_bootstrap_admin_password.get_secret_value(),
                        role=UserRole.ADMIN.value,
                        full_name="System Administrator",
                        actor="startup_bootstrap",
                    )
                    logger.info("bootstrap_admin_created", extra={"extra_fields": {"username": username}})
        except Exception:
            logger.exception("bootstrap_admin_creation_failed")

    # In worker mode the queue is durable: pending runs must survive an API
    # restart, and the worker reclaims abandoned runs by lease. The legacy
    # startup recovery would incorrectly fail every queued job, so it is only
    # used for the in-process background mode.
    if settings.workflow_execution_mode == "background":
        try:
            from app.db.session import SessionLocal
            from app.services.recovery import recover_interrupted_state

            with SessionLocal() as db:
                recovered = recover_interrupted_state(db)
            if any(recovered.values()):
                logger.warning("interrupted_state_recovered", extra={"extra_fields": recovered})
        except Exception:
            logger.exception("interrupted_state_recovery_failed")

    worker = None
    if settings.workflow_execution_mode == "worker" and settings.workflow_worker_embedded:
        try:
            from app.worker import WorkflowWorker

            worker = WorkflowWorker(settings)
            worker.start()
            logger.info("workflow_worker_embedded_started", extra={"extra_fields": {"worker_id": worker.worker_id}})
        except Exception:
            logger.exception("workflow_worker_embedded_start_failed")
            worker = None

    scheduler = None
    if settings.discovery_scheduler_enabled:
        try:
            from app.services.discovery_scheduler import DiscoveryScheduler

            scheduler = DiscoveryScheduler(settings=settings)
            scheduler.start()
            logger.info(
                "discovery_scheduler_started",
                extra={"extra_fields": {"tick_seconds": scheduler.tick_seconds}},
            )
        except Exception:
            logger.exception("discovery_scheduler_start_failed")
            scheduler = None

    try:
        async with mcp_http_app.lifespan(app):
            yield
    finally:
        if scheduler is not None:
            scheduler.stop()
        if worker is not None:
            worker.stop()
        # Only shut down what this app instance configured (Phase 7).
        if telemetry_active:
            try:
                from app.telemetry import shutdown_telemetry

                shutdown_telemetry()
            except Exception:
                logger.exception("telemetry_shutdown_failed")
        engine.dispose()
        logger.info("application_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend for the CafeTadris AI Content Intelligence & Production System. "
            "All generated content is Persian; all technical identifiers are English."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        # Phase 7: one server span per request. Incoming W3C trace context is
        # joined automatically; /health traffic is skipped to avoid noise.
        skip_trace = request.url.path in {"/health", "/health/live", "/health/ready"}
        if skip_trace:
            response = await call_next(request)
            duration_ms = int((time.perf_counter() - start) * 1000)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request_completed",
                extra={
                    "request_id": request_id,
                    "extra_fields": {
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                    },
                },
            )
            return response

        from app.telemetry import get_tracer, record_span_error, record_span_ok

        with get_tracer().start_as_current_span(
            "http.request",
            kind=trace.SpanKind.SERVER,
            attributes={
                "http.request.method": request.method,
                "url.path": request.url.path,
                "http.request.id": request_id,
            },
        ) as span:
            try:
                response = await call_next(request)
            except Exception as exc:
                duration_ms = int((time.perf_counter() - start) * 1000)
                record_span_error(span, exc)
                logger.exception(
                    "request_failed",
                    extra={
                        "request_id": request_id,
                        "extra_fields": {
                            "method": request.method,
                            "path": request.url.path,
                            "duration_ms": duration_ms,
                        },
                    },
                )
                raise
            duration_ms = int((time.perf_counter() - start) * 1000)
            span.set_attribute("http.response.status_code", response.status_code)
            record_span_ok(span)
            response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_completed",
            extra={
                "request_id": request_id,
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            },
        )
        return response

    register_error_handlers(app)
    app.include_router(api_router)

    # Input tools for agents: YouTube, DuckDuckGo, RSS and manual sources.
    app.mount("/mcp", mcp_http_app)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name, "version": settings.app_version}

    @app.get("/health/live", tags=["health"])
    def liveness() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready", tags=["health"])
    def readiness() -> JSONResponse:
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.exception("readiness_database_unavailable")
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "unreachable"},
            )
        return JSONResponse(status_code=200, content={"status": "ready", "database": "reachable"})

    return app


app = create_app()
