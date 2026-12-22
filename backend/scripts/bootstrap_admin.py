"""Interactive first administrator provisioning after production migrations."""

from getpass import getpass

from sqlalchemy import text

from app.core.config import settings, validate_settings
from app.core.security import get_password_hash
from app.db.session import SessionLocal, engine
from app.models import User
from app.models.enums import UserRole
from app.schemas.auth import UserCreate
from app.services.audit_service import write_audit_log


def create_first(db, account: UserCreate):
    db.execute(text("SELECT pg_advisory_xact_lock(603902)"))
    if db.query(User).first():
        raise RuntimeError(
            "Bootstrap requires an empty user directory. Use invitations."
        )
    if len(account.password.encode()) > 72 or len(account.password) < 14:
        raise ValueError("Choose at least 14 characters, at most 72 UTF-8 bytes.")
    user = User(
        full_name=account.full_name,
        email=account.email,
        role=UserRole.SUPER_ADMIN,
        hashed_password=get_password_hash(account.password),
    )
    db.add(user)
    db.flush()
    write_audit_log(
        db, actor=user, action="auth.bootstrap", entity_type="User", entity_id=user.id
    )
    db.commit()


if __name__ == "__main__":
    validate_settings()
    if (
        settings.environment != "production"
        or engine.dialect.name != "postgresql"
        or engine.url.database == "roster_portfolio_demo"
    ):
        raise SystemExit("Run only against the migrated production service.")
    name = input("Full name > ").strip()
    email = input("Email > ").strip()
    password = getpass("New password > ")
    if password != getpass("Confirm password > "):
        raise SystemExit("The passwords do not match.")
    try:
        account = UserCreate(
            full_name=name, email=email, password=password, role=UserRole.SUPER_ADMIN
        )
    except ValueError:
        raise SystemExit("Check the name, email and password length.") from None
    with SessionLocal() as db:
        create_first(db, account)
    print("Administrator created. Sign in and invite the team.")
