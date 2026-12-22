from datetime import datetime, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ClinicStatus = Literal["draft", "published", "cancelled", "completed"]


class ClinicSessionFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_id: int = Field(gt=0)
    doctor_id: int | None = Field(default=None, gt=0)
    display_title: str = Field(min_length=2, max_length=160)
    starts_at: datetime
    ends_at: datetime
    timezone: str = Field(min_length=1, max_length=64)
    location_name: str = Field(min_length=2, max_length=160)
    public_note: str | None = Field(default=None, max_length=500)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_aware_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Session start and end must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def require_known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA timezone name.") from exc
        return value

    @model_validator(mode="after")
    def end_after_start(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Session end must be after its start.")
        return self


class ClinicSessionCreate(ClinicSessionFields):
    pass


class ClinicSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    department_id: int | None = Field(default=None, gt=0)
    doctor_id: int | None = Field(default=None, gt=0)
    display_title: str | None = Field(default=None, min_length=2, max_length=160)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    location_name: str | None = Field(default=None, min_length=2, max_length=160)
    public_note: str | None = Field(default=None, max_length=500)
    change_reason: str | None = Field(default=None, min_length=3, max_length=500)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_aware_time(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Session start and end must include a timezone offset.")
        return value

    @field_validator("timezone")
    @classmethod
    def require_known_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA timezone name.") from exc
        return value


class ClinicSessionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    confirm: bool = False
    public_notice: str | None = Field(default=None, min_length=3, max_length=300)


class ClinicSessionRead(BaseModel):
    @field_validator(
        "starts_at", "ends_at", "published_at", "cancelled_at", "created_at", "updated_at",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def normalize_database_datetime(cls, value):
        if isinstance(value, datetime) and (value.tzinfo is None or value.utcoffset() is None):
            return value.replace(tzinfo=timezone.utc)
        return value

    id: int
    department_id: int
    doctor_id: int | None
    display_title: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    location_name: str
    status: ClinicStatus
    public_note: str | None
    revision: int
    created_by_id: int | None
    updated_by_id: int | None
    published_by_id: int | None
    published_at: datetime | None
    cancelled_by_id: int | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ClinicSessionPreview(BaseModel):
    """The explicit data boundary for a future patient-facing projection."""

    id: int
    department_id: int
    doctor_id: int | None
    title: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    location: str
    status: ClinicStatus
    public_note: str | None


def public_preview(session: Any) -> dict[str, Any]:
    return {
        "id": session.id,
        "department_id": session.department_id,
        "doctor_id": session.doctor_id,
        "title": session.display_title,
        "starts_at": session.starts_at,
        "ends_at": session.ends_at,
        "timezone": session.timezone,
        "location": session.location_name,
        "status": session.status,
        "public_note": session.public_note,
    }
