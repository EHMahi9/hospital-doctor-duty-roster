from pathlib import Path

from alembic import command
from alembic.config import Config

from app.db.session import engine

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def alembic_config() -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return config


def run_migrations() -> None:
    config = alembic_config()

    # The first production deployment predates Alembic and created its schema
    # with SQLAlchemy's ``create_all``.  Treat that database as a legacy
    # baseline: create any newer model tables, add the one column introduced
    # after that deployment, and let Alembic record the current revision.  A
    # normal empty database still follows the complete migration chain below.
    if engine.dialect.name == "postgresql":
        from sqlalchemy import inspect, text

        inspector = inspect(engine)
        if inspector.has_table("departments") and not inspector.has_table("alembic_version"):
            from app.db.base import Base
            from app import models  # noqa: F401  # register all model tables

            Base.metadata.create_all(bind=engine)
            if inspector.has_table("notifications"):
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "ALTER TABLE notifications "
                            "ADD COLUMN IF NOT EXISTS read_at TIMESTAMP WITH TIME ZONE"
                        )
                    )
            command.stamp(config, "head")
            return

    command.upgrade(config, "head")
