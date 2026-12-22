"""Authenticated administration for explicitly managed clinic sessions."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.clinic_session import ClinicSessionEvent
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.clinic_session import (
    ClinicSessionCreate,
    ClinicSessionDecision,
    ClinicSessionPreview,
    ClinicSessionRead,
    ClinicSessionUpdate,
    public_preview,
)
from app.services.clinic_session_service import ClinicSessionService

router = APIRouter()
clinic_admin = require_roles(UserRole.ADMIN, UserRole.SUPER_ADMIN)


@router.get("/admin", response_model=list[ClinicSessionRead])
def list_sessions(
    status_filter: str | None = Query(default=None, alias="status", pattern="^(draft|published|cancelled|completed)$"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    return ClinicSessionService(db).list(status_filter=status_filter, limit=limit, offset=offset)


@router.post("/admin", response_model=ClinicSessionRead, status_code=201)
def create_session(
    payload: ClinicSessionCreate,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    return ClinicSessionService(db).create(actor=actor, payload=payload)


@router.post("/admin/{session_id}/preview", response_model=ClinicSessionPreview)
def preview_session(
    session_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    session = ClinicSessionService(db).get(session_id)
    return public_preview(session)


@router.get("/admin/{session_id}", response_model=ClinicSessionRead)
def get_session(
    session_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    return ClinicSessionService(db).get(session_id)


@router.patch("/admin/{session_id}", response_model=ClinicSessionRead)
def update_session(
    session_id: int,
    payload: ClinicSessionUpdate,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    return ClinicSessionService(db).update(session_id=session_id, actor=actor, payload=payload)


@router.post("/admin/{session_id}/publish", response_model=ClinicSessionRead)
def publish_session(
    session_id: int,
    payload: ClinicSessionDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    if not payload.confirm:
        raise HTTPException(422, "Explicit confirmation is required to publish a clinic session.")
    return ClinicSessionService(db).publish(
        session_id=session_id, actor=actor, expected_revision=payload.expected_revision
    )


@router.post("/admin/{session_id}/cancel", response_model=ClinicSessionRead)
def cancel_session(
    session_id: int,
    payload: ClinicSessionDecision,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    if not payload.confirm:
        raise HTTPException(422, "Explicit confirmation is required to cancel a clinic session.")
    if not payload.public_notice:
        raise HTTPException(422, "A patient-facing cancellation notice is required.")
    return ClinicSessionService(db).cancel(
        session_id=session_id,
        actor=actor,
        expected_revision=payload.expected_revision,
        public_notice=payload.public_notice,
    )


@router.get("/admin/{session_id}/events")
def session_events(
    session_id: int,
    db: Session = Depends(get_db),
    actor: User = Depends(clinic_admin),
):
    service = ClinicSessionService(db)
    service.get(session_id)
    events = (
        db.query(ClinicSessionEvent)
        .filter(ClinicSessionEvent.clinic_session_id == session_id)
        .order_by(ClinicSessionEvent.created_at, ClinicSessionEvent.id)
        .all()
    )
    return [
        {
            "id": event.id,
            "action": event.action,
            "actor_id": event.actor_id,
            "revision": event.revision,
            "change_reason": event.change_reason,
            "before": event.before_json,
            "after": event.after_json,
            "created_at": event.created_at,
        }
        for event in events
    ]
