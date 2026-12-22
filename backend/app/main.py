from contextlib import asynccontextmanager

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
if demo:
    from app import portfolio


@asynccontextmanager
async def lifespan(_: FastAPI):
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
    run_migrations()
    db = SessionLocal()
    try:
        ensure_initial_data(db)
    finally:
        db.close()
    yield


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
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "hospital-roster-api"}


@app.get("/ready")
def ready() -> JSONResponse:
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
