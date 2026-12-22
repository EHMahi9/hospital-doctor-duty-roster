from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models.clinic_session import ClinicSession, ClinicSessionEvent
from app.models.department import Department
from app.models.doctor import Doctor
from app.models.user import User
from app.schemas.clinic_session import ClinicSessionCreate, ClinicSessionUpdate
from app.services.audit_service import write_audit_log


class ClinicSessionService:
    def __init__(self, db: Session):
        self.db = db

    def list(self, *, status_filter: str | None = None, limit: int = 50, offset: int = 0) -> list[ClinicSession]:
        query = self.db.query(ClinicSession)
        if status_filter:
            query = query.filter(ClinicSession.status == status_filter)
        return query.order_by(ClinicSession.starts_at, ClinicSession.id).offset(offset).limit(limit).all()

    def get(self, session_id: int) -> ClinicSession:
        session = self.db.query(ClinicSession).filter(ClinicSession.id == session_id).one_or_none()
        if not session:
            raise HTTPException(404, "Clinic session not found.")
        return session

    def create(self, *, actor: User, payload: ClinicSessionCreate) -> ClinicSession:
        values = payload.model_dump()
        self._validate_references(values)
        session = ClinicSession(**values, status="draft", created_by_id=actor.id, updated_by_id=actor.id)
        self.db.add(session)
        self.db.flush()
        self._record(session, actor, "created", None)
        self.db.commit()
        self.db.refresh(session)
        return session

    def update(self, *, session_id: int, actor: User, payload: ClinicSessionUpdate) -> ClinicSession:
        session = self._locked_session(session_id)
        self._require_revision(session, payload.expected_revision)
        if session.status not in {"draft", "published"}:
            raise HTTPException(409, "Cancelled or completed sessions cannot be edited.")

        request_values = payload.model_dump(exclude_unset=True)
        expected_revision = request_values.pop("expected_revision")
        reason = request_values.pop("change_reason", None)
        if session.status == "published" and not reason:
            raise HTTPException(422, "A change reason is required when editing a published session.")
        if not request_values:
            raise HTTPException(422, "Provide at least one field to update.")

        merged = {
            "department_id": session.department_id,
            "doctor_id": session.doctor_id,
            "display_title": session.display_title,
            "starts_at": session.starts_at,
            "ends_at": session.ends_at,
            "timezone": session.timezone,
            "location_name": session.location_name,
            "public_note": session.public_note,
        }
        merged.update(request_values)
        start = self._as_utc(merged["starts_at"])
        end = self._as_utc(merged["ends_at"])
        if start >= end:
            raise HTTPException(422, "Session end must be after its start.")
        self._validate_references(merged)
        before = self._snapshot(session)
        updated = self._cas_update(session, expected_revision, request_values, actor)
        if not updated:
            raise self._stale(session_id, expected_revision)
        self.db.refresh(session)
        self._record(session, actor, "updated", before, reason=reason)
        self.db.commit()
        self.db.refresh(session)
        return session

    def publish(self, *, session_id: int, actor: User, expected_revision: int) -> ClinicSession:
        session = self._locked_session(session_id)
        self._require_revision(session, expected_revision)
        if session.status != "draft":
            raise HTTPException(409, "Only a draft clinic session can be published.")
        if session.starts_at >= session.ends_at:
            raise HTTPException(422, "Session end must be after its start.")
        before = self._snapshot(session)
        changed = self._cas_update(
            session,
            expected_revision,
            {"status": "published", "published_by_id": actor.id, "published_at": utcnow()},
            actor,
        )
        if not changed:
            raise self._stale(session_id, expected_revision)
        self.db.refresh(session)
        self._record(session, actor, "published", before)
        self.db.commit()
        self.db.refresh(session)
        return session

    def cancel(
        self, *, session_id: int, actor: User, expected_revision: int, public_notice: str
    ) -> ClinicSession:
        session = self._locked_session(session_id)
        self._require_revision(session, expected_revision)
        if session.status not in {"draft", "published"}:
            raise HTTPException(409, "Only a draft or published session can be cancelled.")
        before = self._snapshot(session)
        changed = self._cas_update(
            session,
            expected_revision,
            {
                "status": "cancelled",
                "public_note": public_notice,
                "cancelled_by_id": actor.id,
                "cancelled_at": utcnow(),
            },
            actor,
        )
        if not changed:
            raise self._stale(session_id, expected_revision)
        self.db.refresh(session)
        self._record(session, actor, "cancelled", before)
        self.db.commit()
        self.db.refresh(session)
        return session

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _validate_references(self, values: dict) -> None:
        department = self.db.query(Department).filter(Department.id == values["department_id"]).one_or_none()
        if not department or not department.is_active:
            raise HTTPException(422, "Choose an active department.")
        doctor_id = values.get("doctor_id")
        if doctor_id is not None:
            doctor = self.db.query(Doctor).filter(Doctor.id == doctor_id).one_or_none()
            if not doctor or not doctor.is_active:
                raise HTTPException(422, "Choose an active doctor.")
            if doctor.department_id != department.id:
                raise HTTPException(422, "Doctor must belong to the selected department.")
        timezone_name = values["timezone"]
        try:
            ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, "Use a valid IANA timezone name.") from exc
        for key in ("starts_at", "ends_at"):
            value = values[key]
            if value.tzinfo is None or value.utcoffset() is None:
                # SQLite drops timezone metadata for DateTime(timezone=True). Values
                # written by this service are normalized to UTC before persistence.
                value = value.replace(tzinfo=timezone.utc)
            values[key] = value.astimezone(timezone.utc)

    def _locked_session(self, session_id: int) -> ClinicSession:
        session = (
            self.db.query(ClinicSession)
            .filter(ClinicSession.id == session_id)
            .with_for_update()
            .populate_existing()
            .one_or_none()
        )
        if not session:
            raise HTTPException(404, "Clinic session not found.")
        return session

    @staticmethod
    def _require_revision(session: ClinicSession, expected_revision: int) -> None:
        if session.revision != expected_revision:
            raise HTTPException(
                409,
                {
                    "code": "STALE_CLINIC_SESSION",
                    "message": "Clinic session changed. Refresh and review the latest version.",
                    "expected_revision": expected_revision,
                    "current_revision": session.revision,
                },
            )

    def _cas_update(self, session, expected_revision: int, values: dict, actor: User) -> bool:
        result = self.db.execute(
            update(ClinicSession)
            .where(ClinicSession.id == session.id, ClinicSession.revision == expected_revision)
            .values(
                **values,
                updated_by_id=actor.id,
                updated_at=utcnow(),
                revision=expected_revision + 1,
            )
        )
        if result.rowcount != 1:
            self.db.rollback()
            return False
        return True

    def _stale(self, session_id: int, expected_revision: int) -> HTTPException:
        self.db.rollback()
        current = self.db.query(ClinicSession).filter(ClinicSession.id == session_id).one_or_none()
        revision = current.revision if current else None
        return HTTPException(
            409,
            {
                "code": "STALE_CLINIC_SESSION",
                "message": "Clinic session changed. Refresh and review the latest version.",
                "expected_revision": expected_revision,
                "current_revision": revision,
            },
        )

    def _record(
        self, session, actor: User, action: str, before: dict | None, reason: str | None = None
    ) -> None:
        self.db.add(
            ClinicSessionEvent(
                clinic_session_id=session.id,
                actor_id=actor.id,
                action=action,
                change_reason=reason,
                revision=session.revision,
                before_json=before,
                after_json=self._snapshot(session),
            )
        )
        self._write_audit(session, actor, f"clinic_session.{action}")

    def _write_audit(self, session, actor: User, action: str) -> None:
        write_audit_log(
            self.db,
            actor=actor,
            action=action,
            entity_type="ClinicSession",
            entity_id=session.id,
            metadata={"revision": session.revision},
        )

    @staticmethod
    def _snapshot(session) -> dict:
        def iso_utc(value):
            if value.tzinfo is None or value.utcoffset() is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).isoformat()

        return {
            "department_id": session.department_id,
            "doctor_id": session.doctor_id,
            "display_title": session.display_title,
            "starts_at": iso_utc(session.starts_at),
            "ends_at": iso_utc(session.ends_at),
            "timezone": session.timezone,
            "location_name": session.location_name,
            "status": session.status,
            "public_note": session.public_note,
            "revision": session.revision,
        }
