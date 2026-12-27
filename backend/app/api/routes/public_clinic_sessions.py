"""Anonymous, read-only public clinic-session listing (enabled by default; gate via ENABLE_PUBLIC_CLINIC_SCHEDULE)."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.clinic_session import ClinicSession
from app.schemas.public_clinic_session import PublicClinicSessionList

router = APIRouter()


def _aware_utc(value: datetime | None, *, fallback: datetime) -> datetime:
    if value is None:
        return fallback
    if value.tzinfo is None or value.utcoffset() is None:
        raise HTTPException(422, "Schedule range must include timezone offsets.")
    return value.astimezone(timezone.utc)


@router.get("", response_model=PublicClinicSessionList)
def public_clinic_sessions(
    starts_after: datetime | None = None,
    starts_before: datetime | None = None,
    q: str | None = Query(default=None, min_length=1, max_length=80),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    cancellation_offset: int = Query(default=0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    if not settings.enable_public_clinic_schedule:
        raise HTTPException(503, "The clinic schedule is not currently available.")

    now = datetime.now(timezone.utc)
    lower = _aware_utc(starts_after, fallback=now)
    upper = _aware_utc(starts_before, fallback=lower + timedelta(days=7))
    if upper <= lower:
        raise HTTPException(422, "Schedule range end must be after its start.")
    if upper - lower > timedelta(days=31):
        raise HTTPException(422, "Schedule range cannot exceed 31 days.")

    query = db.query(ClinicSession).filter(
        ClinicSession.status == "published",
        ClinicSession.starts_at >= lower,
        ClinicSession.starts_at < upper,
    )
    if q:
        if not q.strip():
            raise HTTPException(422, "Search text cannot be blank.")
        pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                ClinicSession.display_title.ilike(pattern),
                ClinicSession.location_name.ilike(pattern),
                ClinicSession.public_note.ilike(pattern),
            )
        )
    rows = (
        query.order_by(ClinicSession.starts_at.asc(), ClinicSession.id.asc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    cancellation_query = db.query(ClinicSession).filter(
        ClinicSession.status == "cancelled",
        ClinicSession.published_at.is_not(None),
        ClinicSession.public_note.is_not(None),
        ClinicSession.starts_at >= lower,
        ClinicSession.starts_at < upper,
    )
    if q:
        pattern = f"%{q.strip()}%"
        cancellation_query = cancellation_query.filter(
            or_(
                ClinicSession.display_title.ilike(pattern),
                ClinicSession.location_name.ilike(pattern),
                ClinicSession.public_note.ilike(pattern),
            )
        )
    cancellation_rows = (
        cancellation_query.order_by(ClinicSession.starts_at.asc(), ClinicSession.id.asc())
        .offset(cancellation_offset)
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    has_more_cancellations = len(cancellation_rows) > limit
    rows = rows[:limit]
    cancellation_rows = cancellation_rows[:limit]
    last_updated = max((row.updated_at for row in [*rows, *cancellation_rows]), default=now)
    if last_updated.tzinfo is None:
        last_updated = last_updated.replace(tzinfo=timezone.utc)
    sessions = []
    cancellations = []
    for row in cancellation_rows:
        starts_at = row.starts_at
        if starts_at.tzinfo is None:
            starts_at = starts_at.replace(tzinfo=timezone.utc)
        cancellations.append(
            {
                "title": row.display_title,
                "starts_at": starts_at.astimezone(timezone.utc),
                "timezone": row.timezone,
                "location": row.location_name,
                "status": "cancelled",
                "public_notice": row.public_note,
            }
        )
    for row in rows:
        starts_at = row.starts_at
        ends_at = row.ends_at
        updated_at = row.updated_at
        if starts_at.tzinfo is None:
            starts_at = starts_at.replace(tzinfo=timezone.utc)
        if ends_at.tzinfo is None:
            ends_at = ends_at.replace(tzinfo=timezone.utc)
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        sessions.append(
            {
                "title": row.display_title,
                "starts_at": starts_at.astimezone(timezone.utc),
                "ends_at": ends_at.astimezone(timezone.utc),
                "timezone": row.timezone,
                "location": row.location_name,
                "status": "published",
                "public_note": row.public_note,
            }
        )
    return {
        "schema_version": "1",
        "generated_at": now,
        "last_updated": last_updated.astimezone(timezone.utc),
        "next_offset": offset + limit if has_more else None,
        "cancellations_next_offset": cancellation_offset + limit if has_more_cancellations else None,
        "sessions": sessions,
        "cancellations": cancellations,
    }
