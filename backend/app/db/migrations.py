from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.db.session import engine

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def _has_alembic_version() -> bool:
    inspector = inspect(engine)
    if not inspector.has_table("alembic_version"):
        return False
    with engine.connect() as connection:
        row = connection.execute(text("SELECT 1 FROM alembic_version LIMIT 1")).first()
        return row is not None


def _is_legacy_database() -> bool:
    """Detect a database created by the legacy ``create_all`` startup."""
    inspector = inspect(engine)
    if not inspector.has_table("departments"):
        return False
    return not _has_alembic_version()


def _bootstrap_legacy_database() -> None:
    from app.db.base import Base
    from app import models  # noqa: F401  # register all model tables

    Base.metadata.create_all(bind=engine)
    if inspect(engine).has_table("notifications"):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE notifications "
                    "ADD COLUMN IF NOT EXISTS read_at TIMESTAMP WITH TIME ZONE"
                )
            )
    command.stamp(alembic_config(), "head")


def run_migrations() -> None:
    config = alembic_config()

    # The first production deployment predates Alembic and created its schema
    # with SQLAlchemy's ``create_all``.  Treat that database as a legacy
    # baseline: create any newer model tables, add the one column introduced
    # after that deployment, and let Alembic record the current revision.  A
    # normal empty database still follows the complete migration chain below.
    if engine.dialect.name == "postgresql" and _is_legacy_database():
        _bootstrap_legacy_database()
        return

    command.upgrade(config, "head")
