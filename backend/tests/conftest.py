import os
import uuid

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-roster-regressions-0123456789")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.db.base import Base


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "sqlite://")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def is_postgres() -> bool:
    return database_url().startswith("postgresql")


def _make_engine():
    url = database_url()
    if is_postgres():
        schema = f"test_roster_{uuid.uuid4().hex[:12]}"
        admin_engine = create_engine(url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
        Base.metadata.create_all(bind=engine)
        return engine, (admin_engine, schema)

    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine, None


def _dispose_engine(engine, cleanup) -> None:
    engine.dispose()
    if cleanup:
        admin_engine, schema = cleanup
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()


def _build_app(engine):
    from fastapi import FastAPI
    from app.api.router import api_router
    from app.db.session import get_db

    TestingSession = sessionmaker(bind=engine)
    app = FastAPI()
    app.include_router(api_router, prefix="/api")

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app, TestingSession


@pytest.fixture()
def db_session():
    engine, cleanup = _make_engine()
    TestingSession = sessionmaker(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        _dispose_engine(engine, cleanup)


@pytest.fixture()
def api_env():
    from fastapi.testclient import TestClient

    engine, cleanup = _make_engine()
    app, TestingSession = _build_app(engine)
    client = TestClient(app)
    try:
        yield client, TestingSession
    finally:
        _dispose_engine(engine, cleanup)


@pytest.fixture()
def postgres_app_env():
    if not is_postgres():
        pytest.skip("PostgreSQL-specific concurrency test requires DATABASE_URL pointing to PostgreSQL.")
    engine, cleanup = _make_engine()
    app, TestingSession = _build_app(engine)
    try:
        yield app, TestingSession
    finally:
        _dispose_engine(engine, cleanup)
