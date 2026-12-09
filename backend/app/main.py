"""FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from datetime import timedelta

from sqlalchemy import func, select

from app.api import incidents_alerts, system, websites
from app.core.config import BACKEND_DIR, PROJECT_DIR, get_settings
from app.core.logging import log_event, setup_logging
from app.db import session as db_session
from app.db.models import Website, utcnow
from app.monitoring.scheduler import scheduler
from app.services.settings_service import ensure_defaults

log = logging.getLogger("sentinel.app")

DEMO_SITES = [
    ("Example Domain", "https://example.com", None),
    ("GitHub", "https://github.com", None),
    ("Python.org", "https://www.python.org", None),
    ("Cloudflare", "https://www.cloudflare.com", None),
    ("Expired SSL (badssl)", "https://expired.badssl.com/", None),
    ("Self-signed SSL (badssl)", "https://self-signed.badssl.com/", None),
    ("HTTP 500 endpoint", "https://httpbin.org/status/500", None),
]


def run_migrations() -> None:
    """Apply Alembic migrations (creates the schema on first start)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", get_settings().database_url)
    command.upgrade(cfg, "head")


def init_database(seed: bool | None = None) -> None:
    settings = get_settings()
    if settings.auto_migrate:
        run_migrations()
    else:
        from app.db.session import Base

        Base.metadata.create_all(db_session.engine)
    with db_session.session_scope() as db:
        ensure_defaults(db)
        should_seed = settings.seed_demo_data if seed is None else seed
        if should_seed and (db.scalar(select(func.count(Website.id))) or 0) == 0:
            sites = list(DEMO_SITES)
            if settings.demo_mode:
                sites.append(("Demo Target (simulated)", f"{settings.public_base_url.rstrip('/')}/api/demo/target", None))
            for i, (name, url, expected) in enumerate(sites):
                db.add(Website(name=name, url=url, expected_status=expected, interval_seconds=60,
                               timeout_seconds=10, check_ssl=url.startswith("https"),
                               next_check_at=utcnow() + timedelta(seconds=3 + 2 * i),  # stagger first checks
                               tags="demo"))
            log_event(db, "seed.completed", f"Seeded {len(sites)} demo websites")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings)
    init_database()
    log_event(None, "app.started", f"{settings.app_name} started ({settings.environment}, "
              f"{'sqlite' if settings.is_sqlite else 'postgresql'})")
    if settings.scheduler_enabled:
        scheduler.start()
    yield
    await scheduler.stop()
    log_event(None, "app.stopped", "Application stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="UptimeSentinel — Website Uptime, SSL & Incident Response API",
        version="1.0.0",
        description=(
            "REST API for the UptimeSentinel monitoring platform: website registration, availability and latency "
            "checks, SSL certificate inspection, alerting with de-duplication, incident management, "
            "structured logs, analytics, cloud probes and infrastructure health."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.url.path,
                      extra={"event": "api.error", "error": str(exc)})
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    prefix = settings.api_prefix
    app.include_router(websites.router, prefix=prefix)
    app.include_router(incidents_alerts.incidents_router, prefix=prefix)
    app.include_router(incidents_alerts.alerts_router, prefix=prefix)
    app.include_router(incidents_alerts.ssl_router, prefix=prefix)
    app.include_router(system.logs_router, prefix=prefix)
    app.include_router(system.analytics_router, prefix=prefix)
    app.include_router(system.system_router, prefix=prefix)
    app.include_router(system.cloud_router, prefix=prefix)
    app.include_router(system.demo_router, prefix=prefix)
    app.include_router(system.metrics_router)

    # Serve the built React app when present (single-container deployments)
    dist = Path(PROJECT_DIR / "frontend" / "dist")
    if dist.is_dir() and (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            api_root = prefix.strip("/")
            if full_path == api_root or full_path.startswith(api_root + "/"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        async def root():
            return {"service": settings.app_name, "docs": "/docs", "health": f"{prefix}/health"}

    return app


app = create_app()
