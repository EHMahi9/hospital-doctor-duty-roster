from functools import lru_cache

from urllib.parse import urlsplit

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Hospital Doctor Duty Roster API"
    clinic_name: str = "City Specialized Hospital & Diagnostic Center"
    clinic_tagline: str = "Monthly Duty Roster & Shift Governance"
    clinic_address: str = "Dhaka, Bangladesh"
    clinic_phone: str = "+880 1879-450876"
    environment: str = "development"
    api_prefix: str = "/api"
    database_url: str = "postgresql+psycopg://roster:roster@localhost:5432/roster_db"
    secret_key: str = ""
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 12
    backend_cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    backend_cors_origin_regex: str = ""
    first_super_admin_email: str | None = None
    first_super_admin_password: str | None = None
    default_admin_email: str | None = None
    default_admin_password: str | None = None
    allow_public_registration: bool = False
    enable_public_clinic_schedule: bool = False
    invitation_expire_hours: int = 72
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str = "noreply@hospital.bd"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def backend_cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.backend_cors_origins.split(",") if item.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+psycopg://", 1)
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        return self.database_url


def validate_settings() -> None:
    if settings.environment not in {"development","test","production","demo"}:
        raise RuntimeError("Invalid ENVIRONMENT.")
    if settings.environment == "test":
        return
    if settings.environment == "development":
        if settings.allow_public_registration or "*" in settings.backend_cors_origins:
            raise RuntimeError("Local development cannot enable public registration or wildcard CORS.")
        return
    if len(settings.secret_key or "") < 32 or settings.secret_key in {"change-me-in-production", "secret"}:
        raise RuntimeError("SECRET_KEY must be set to a strong random value in production.")
    if not 1 <= settings.access_token_expire_minutes <= 720:
        raise RuntimeError("Set a token lifetime between 1 and 720 minutes.")
    if "*" in settings.backend_cors_origins:
        raise RuntimeError("Wildcard origins are disabled.")
    if settings.allow_public_registration:
        raise RuntimeError("Public registration must be disabled in production.")
    # The isolated demo is served through its own same-origin Nginx proxy and
    # intentionally has no browser CORS allowlist.
    if settings.environment == "demo":
        if settings.backend_cors_origin_regex or settings.smtp_host:
            raise RuntimeError("The portfolio demo must use same-origin access with SMTP disabled.")
        return
    origins=settings.backend_cors_origins_list
    if not origins or any(urlsplit(origin).scheme!="https" or not urlsplit(origin).hostname or urlsplit(origin).path for origin in origins):
        raise RuntimeError("Production CORS requires exact HTTPS origins.")
    if settings.smtp_port < 1 or settings.smtp_port > 65535:
        raise RuntimeError("SMTP_PORT must be a valid TCP port.")
    if settings.backend_cors_origin_regex:
        raise RuntimeError("BACKEND_CORS_ORIGIN_REGEX must be empty in production; list approved origins explicitly.")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
