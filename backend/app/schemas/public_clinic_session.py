from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PublicClinicSessionRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    starts_at: datetime
    ends_at: datetime
    timezone: str
    location: str
    status: str
    public_note: str | None


class PublicClinicCancellationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    starts_at: datetime
    timezone: str
    location: str
    status: str
    public_notice: str


class PublicClinicSessionList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str
    generated_at: datetime
    last_updated: datetime
    next_offset: int | None
    cancellations_next_offset: int | None
    sessions: list[PublicClinicSessionRead]
    cancellations: list[PublicClinicCancellationRead]
