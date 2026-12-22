from pathlib import Path
import os
import re
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL", "sqlite://")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _run_alembic(database_url: str, *args: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    env.setdefault("SECRET_KEY", "test-secret-key-for-roster-migrations-0123456789")
    env.setdefault("ENVIRONMENT", "test")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise AssertionError(f"alembic {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")


def _create_temp_database(base_url: str) -> tuple[str, str]:
    admin_engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
    name = f"roster_mig_{uuid.uuid4().hex[:10]}"
    with admin_engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(base_url).set(database=name)
    return url.render_as_string(hide_password=False), name


def _drop_temp_database(base_url: str, name: str) -> None:
    admin_engine = create_engine(base_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        admin_engine.dispose()


def test_alembic_upgrade_and_downgrade_on_sqlite(tmp_path):
    db_path = tmp_path / "migration%20test.db"
    url = f"sqlite:///{db_path}"
    _run_alembic(url, "upgrade", "head")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert {
            "departments",
            "users",
            "doctors",
            "invitations",
            "leave_requests",
            "roster_revisions",
            "duty_assignments",
            "roster_drafts",
            "roster_versions",
            "roster_draft_assignments",
            "clinic_sessions",
            "clinic_session_events",
        }.issubset(tables)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0004_clinic_sessions"
    finally:
        engine.dispose()
    _run_alembic(url, "downgrade", "base")
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        assert "roster_drafts" not in tables
        assert "duty_assignments" not in tables
        assert "clinic_sessions" not in tables
        assert "clinic_session_events" not in tables
    finally:
        engine.dispose()
    _run_alembic(url, "upgrade", "head")


def test_schema_reference_lists_every_model_table():
    from app.db.base import Base
    import app.models  # noqa: F401

    schema_sql = (REPO_ROOT / "docs" / "POSTGRES_SCHEMA.sql").read_text()
    documented = set(re.findall(r"CREATE TABLE\s+([a-z_]+)", schema_sql))
    assert set(Base.metadata.tables) == documented


def test_postgres_empty_and_populated_upgrades():
    base_url = _database_url()
    if not base_url.startswith("postgresql"):
        pytest.skip("PostgreSQL migration test requires DATABASE_URL pointing to PostgreSQL.")

    empty_url, empty_name = _create_temp_database(base_url)
    populated_url, populated_name = _create_temp_database(base_url)
    try:
        _run_alembic(empty_url, "upgrade", "head")
        engine = create_engine(empty_url)
        try:
            tables = set(inspect(engine).get_table_names())
            assert "roster_drafts" in tables and "roster_draft_assignments" in tables and "roster_versions" in tables
            with engine.connect() as connection:
                data_type = connection.execute(
                    text(
                        "SELECT data_type FROM information_schema.columns "
                        "WHERE table_name = 'duty_assignments' AND column_name = 'created_at'"
                    )
                ).scalar_one()
                assert data_type == "timestamp with time zone"
                assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0004_clinic_sessions"
        finally:
            engine.dispose()

        # Simulate a populated Phase 01 deployment, then upgrade to Phase 02.
        _run_alembic(populated_url, "upgrade", "0001_phase01_baseline")
        engine = create_engine(populated_url)
        try:
            with engine.begin() as connection:
                connection.execute(
                    text("INSERT INTO departments (name, code) VALUES ('Emergency', 'EMR')")
                )
                connection.execute(
                    text(
                        "INSERT INTO users (email, full_name, hashed_password, role) "
                        "VALUES ('admin@migration.local', 'Migration Admin', 'hash', 'admin')"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO doctors (name, email, phone, department_id, designation, weekly_off_day) "
                        "VALUES ('Dr. Migration', 'doctor@migration.local', '+8801700000000', 1, 'Medical Officer', 'Friday')"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO duty_assignments (doctor_id, duty_date, duty_type, shift, source) "
                        "VALUES (1, '2027-02-01', 'Emergency Morning', 'morning', 'manual')"
                    )
                )
        finally:
            engine.dispose()

        _run_alembic(populated_url, "upgrade", "head")
        engine = create_engine(populated_url)
        try:
            with engine.connect() as connection:
                assert connection.execute(text("SELECT count(*) FROM duty_assignments")).scalar_one() == 1
                assert connection.execute(text("SELECT count(*) FROM doctors")).scalar_one() == 1
                assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0004_clinic_sessions"
            assert "roster_drafts" in set(inspect(engine).get_table_names())
        finally:
            engine.dispose()

        _run_alembic(populated_url, "downgrade", "0001_phase01_baseline")
        _run_alembic(populated_url, "upgrade", "head")
        engine = create_engine(populated_url)
        try:
            with engine.connect() as connection:
                assert connection.execute(text("SELECT count(*) FROM duty_assignments")).scalar_one() == 1
        finally:
            engine.dispose()
    finally:
        _drop_temp_database(base_url, empty_name)
        _drop_temp_database(base_url, populated_name)
