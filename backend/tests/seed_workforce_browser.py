"""Local fixture for the Playwright workforce case. Run from backend with PYTHONPATH=."""
import os

from app.core.security import get_password_hash
from app.db.migrations import run_migrations
from app.db.session import SessionLocal, engine
from app.models import User
from test_phase03 import seed_workforce


if __name__ == "__main__":
    if os.getenv("E2E_DISPOSABLE_DB") != "1" or engine.url.database != "roster_workforce_test":
        raise SystemExit("Use a fresh disposable database named roster_workforce_test.")
    password = os.environ["E2E_WORKFORCE_PASSWORD"]
    if len(password) < 12:
        raise SystemExit("Choose a synthetic test password of at least 12 characters.")
    run_migrations()
    with SessionLocal() as db:
        if db.query(User).first():
            raise SystemExit("The workforce fixture requires an empty database.")
        seed_workforce(db, get_password_hash(password))
