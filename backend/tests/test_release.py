import pytest
from sqlalchemy import create_engine
from app import portfolio
from app.core.config import settings, validate_settings
from app.core.security import create_access_token, decode_access_token
from app.models import AuditLog, User
from app.models.enums import UserRole
from app.schemas.auth import UserCreate
from scripts.bootstrap_admin import create_first
from conftest import is_postgres


def test_demo_and_clinic_tokens_do_not_cross(monkeypatch):
    clinic = create_access_token(1)
    demo = create_access_token(1, {"visit": "visit_" + "a" * 32})
    monkeypatch.setattr(settings, "environment", "production")
    assert decode_access_token(clinic)
    assert decode_access_token(demo) is None
    monkeypatch.setattr(settings, "environment", "demo")
    assert decode_access_token(clinic) is None
    assert portfolio.claims(demo)["sub"] == "1"


def test_demo_fail_closed(monkeypatch, api_env):
    client, _ = api_env
    assert client.post("/api/demo/session", json={"role": "admin"}).status_code == 404
    monkeypatch.setattr(settings, "environment", "demo")
    with create_engine("sqlite://").connect() as db, pytest.raises(RuntimeError):
        portfolio.verify_target(db)
    with pytest.raises(ValueError):
        portfolio.Entry(role="super_admin")
    with pytest.raises(ValueError):
        portfolio.Entry(role="doctor", visit="other")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("environment", "prodution"),
        ("backend_cors_origins", "*"),
        ("access_token_expire_minutes", 0),
    ],
)
def test_invalid_hosted_settings(monkeypatch, key, value):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, key, value)
    with pytest.raises(RuntimeError):
        validate_settings()


@pytest.mark.skipif(
    not is_postgres(), reason="Production uses a PostgreSQL transaction lock"
)
def test_bootstrap_once(db_session):
    import secrets

    account = UserCreate(
        full_name="Test Admin", email="test@example.com", password=secrets.token_hex(16)
    )
    create_first(db_session, account)
    assert db_session.query(User).one().role == UserRole.SUPER_ADMIN
    assert db_session.query(AuditLog).one().action == "auth.bootstrap"
    with pytest.raises(RuntimeError):
        create_first(db_session, account)
    db_session.rollback()
    assert db_session.query(User).count() == 1
