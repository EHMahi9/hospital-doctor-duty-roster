import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.router import api_router
from app.core.config import settings, validate_settings
from app.db.init_db import ensure_initial_data
from app.db.migrations import run_migrations
from app.db.session import SessionLocal, engine, get_db
from alembic.script import ScriptDirectory
from app.db.migrations import alembic_config

demo = settings.environment == "demo"
private = demo or settings.environment == "production"
logger = logging.getLogger(__name__)

_initialization_status = "not_started"
_initialization_task: asyncio.Task[None] | None = None
if demo:
    from app import portfolio


def _initialize_database() -> None:
    db = SessionLocal()
    try:
        run_migrations()
        ensure_initial_data(db)
    finally:
        db.close()


async def _initialize_database_in_background() -> None:
    global _initialization_status
    try:
        await asyncio.to_thread(_initialize_database)
    except Exception:
        _initialization_status = "failed"
        logger.exception("Database initialization failed")
    else:
        _initialization_status = "ready"


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _initialization_status, _initialization_task

    validate_settings()
    if demo:
        portfolio.initialize()
        yield
        return
    if engine.url.database == "roster_portfolio_demo":
        raise RuntimeError("The portfolio database is reserved for demo mode.")
    if settings.environment == "production":
        if engine.dialect.name != "postgresql" or engine.url.password == "roster":
            raise RuntimeError("Production requires a dedicated PostgreSQL connection.")
        if settings.default_admin_password or settings.first_super_admin_password:
            raise RuntimeError("Remove seed credentials from production.")

    # Test fixtures create their own schema and do not use this app lifespan.
    # Every deployed non-demo service initializes in the background so Render
    # can observe a listening port before a cold PostgreSQL migration finishes.
    if settings.environment == "test":
        _initialization_status = "starting"
        _initialize_database()
        _initialization_status = "ready"
    else:
        _initialization_status = "starting"
        _initialization_task = asyncio.create_task(_initialize_database_in_background())

    try:
        yield
    finally:
        if _initialization_task and not _initialization_task.done():
            _initialization_task.cancel()
            with suppress(asyncio.CancelledError):
                await _initialization_task
        _initialization_task = None


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Hospital doctor duty roster management system for Bangladesh hospitals.",
    openapi_url=None if private else f"{settings.api_prefix}/openapi.json",
    docs_url=None if private else f"{settings.api_prefix}/docs",
    redoc_url=None if private else f"{settings.api_prefix}/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.backend_cors_origins_list,
    allow_origin_regex=settings.backend_cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_prefix)
if demo:
    app.dependency_overrides[get_db] = portfolio.visit_db
    app.include_router(portfolio.router, prefix=settings.api_prefix + "/demo")


@app.middleware("http")
async def boundaries(request: Request, call_next):
    path = request.url.path
    if demo and (
        path.startswith(settings.api_prefix + "/auth/")
        or (
            path.startswith(settings.api_prefix + "/doctors")
            and request.method not in ("GET", "OPTIONS")
        )
    ):
        return JSONResponse(
            status_code=403,
            content={
                "detail": "Account and directory changes are disabled in the portfolio demo."
            },
        )
    if (
        not demo
        and settings.environment != "test"
        and _initialization_status != "ready"
        and path not in {"/health", "/ready"}
    ):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "The service is initializing. Please retry shortly.",
                "status": _initialization_status,
            },
        )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health() -> JSONResponse:
    if _initialization_status == "failed":
        return JSONResponse(
            status_code=503,
            content={"status": "failed", "service": "hospital-roster-api"},
        )
    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "service": "hospital-roster-api",
            "initialization": _initialization_status,
        },
    )


@app.get("/ready")
def ready() -> JSONResponse:
    if not demo and _initialization_status != "ready":
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "database": "initializing"
                if _initialization_status == "starting"
                else "migration_failed",
            },
        )
    try:
        with engine.connect() as connection:
            if demo:
                connection.execute(text("SELECT 1 FROM public.demo_visits LIMIT 1"))
            else:
                versions = set(
                    connection.scalars(text("SELECT version_num FROM alembic_version"))
                )
                if versions != set(
                    ScriptDirectory.from_config(alembic_config()).get_heads()
                ):
                    return JSONResponse(
                        status_code=503,
                        content={
                            "status": "not_ready",
                            "database": "migration_required",
                        },
                    )
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unavailable"},
        )
    return JSONResponse(status_code=200, content={"status": "ready", "database": "ok"})
