from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_roles
from app.db.base import utcnow
from app.db.session import get_db
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment
from app.models.enums import LeaveStatus, UserRole
from app.models.leave import LeaveRequest
from app.models.user import User
from app.schemas.leave import LeaveConflict, LeaveCreate, LeaveDecision, LeaveRead
from app.services.roster_scheduler import RosterScheduler
from app.services.audit_service import write_audit_log
from app.services.notification_service import queue_system_notification

router = APIRouter()


@router.get("", response_model=list[LeaveRead])
def list_leaves(
    doctor_id: int | None = None,
    status_filter: LeaveStatus | None = Query(default=None, alias="status"),
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[LeaveRequest]:
    query = db.query(LeaveRequest).options(joinedload(LeaveRequest.doctor).joinedload(Doctor.department))
    if current_user.role == UserRole.DOCTOR:
        if not current_user.doctor_profile:
            return []
        query = query.filter(LeaveRequest.doctor_id == current_user.doctor_profile.id)
    elif current_user.role == UserRole.STAFF:
        return []
    if doctor_id:
        query = query.filter(LeaveRequest.doctor_id == doctor_id)
    if status_filter:
        query = query.filter(LeaveRequest.status == status_filter)
    if from_date:
        query = query.filter(LeaveRequest.leave_date >= from_date)
    if to_date:
        query = query.filter(LeaveRequest.leave_date <= to_date)
    return query.order_by(LeaveRequest.leave_date.asc()).all()


@router.post("", response_model=LeaveRead, status_code=status.HTTP_201_CREATED)
def apply_leave(
    payload: LeaveCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> LeaveRequest:
    if current_user.role == UserRole.STAFF:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff accounts can view rosters only.")
    doctor = (
        db.query(Doctor)
        .filter(Doctor.id == payload.doctor_id, Doctor.is_active.is_(True))
        .with_for_update()
        .one_or_none()
    )
    if not doctor:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found.")
    if current_user.role == UserRole.DOCTOR and (not current_user.doctor_profile or current_user.doctor_profile.id != payload.doctor_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctors can only apply leave for themselves.")
    duplicate = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.doctor_id == payload.doctor_id,
            LeaveRequest.leave_date == payload.leave_date,
            LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
        )
        .one_or_none()
    )
    if duplicate:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A leave request already exists for this doctor and date.")
    leave = LeaveRequest(**payload.model_dump(), requested_by_id=current_user.id)
    db.add(leave)
    db.flush()
    write_audit_log(db, actor=current_user, action="leave.apply", entity_type="LeaveRequest", entity_id=leave.id)
    db.commit()
    db.refresh(leave)
    return leave


@router.patch("/{leave_id}/decision", response_model=LeaveRead)
def decide_leave(
    leave_id: int,
    payload: LeaveDecision,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> LeaveRequest:
    if payload.status not in (LeaveStatus.APPROVED, LeaveStatus.REJECTED):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Decision must approve or reject the leave.")
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).one_or_none()
    if not leave:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found.")

    scheduler = RosterScheduler(db)
    period = (leave.leave_date.month, leave.leave_date.year)
    if payload.status == LeaveStatus.APPROVED:
        scheduler._lock_revision_rows([period])
    replacement = None
    # serialize decisions per doctor so concurrent reviews cannot both commit
    db.query(Doctor).filter(Doctor.id == leave.doctor_id).with_for_update().one()
    db.refresh(leave)
    if leave.status != LeaveStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "ALREADY_DECIDED",
                "message": f"Leave request was already {leave.status.value}.",
                "status": leave.status.value,
            },
        )

    if payload.status == LeaveStatus.APPROVED:
        duties = (
            db.query(DutyAssignment)
            .filter(DutyAssignment.doctor_id == leave.doctor_id, DutyAssignment.duty_date == leave.leave_date)
            .order_by(DutyAssignment.id.asc())
            .all()
        )
        if payload.replacement_id is not None:
            if not duties or duties[0].id != payload.assignment_id or payload.expected_revision is None:
                raise HTTPException(409, "Coverage changed. Review the duty again.")
            replacement = db.query(Doctor).filter_by(id=payload.replacement_id).with_for_update().first()
            if not replacement or replacement.id == leave.doctor_id:
                raise HTTPException(409, "Select an eligible replacement.")
            edit = dict(operation="replace", source_assignment_id=payload.assignment_id,
                        doctor_id=replacement.id, expected_revision=payload.expected_revision,
                        month=period[0], year=period[1], reason=f"Leave coverage #{leave.id}")
            if not scheduler.preview_edit(**edit)["allowed"]:
                raise HTTPException(409, "Coverage changed. Check eligibility again.")
        elif duties:
            affected_duties = [
                {
                    "assignment_id": duty.id,
                    "duty_date": duty.duty_date.isoformat(),
                    "duty_type": duty.duty_type.value,
                    "shift": duty.shift.value,
                }
                for duty in duties
            ]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "DUTY_CONFLICT",
                    "message": "Doctor has an assigned duty on this date. Resolve the roster before approving leave.",
                    "affected_duties": affected_duties,
                },
            )

    previous_status = leave.status
    leave.status = payload.status
    leave.reviewed_by_id = current_user.id
    leave.reviewed_at = utcnow()
    queue_system_notification(
        db,
        user=leave.doctor.user,
        title=f"Leave {payload.status.value}",
        message=f"Your leave request for {leave.leave_date.isoformat()} has been {payload.status.value}.",
    )
    write_audit_log(
        db,
        actor=current_user,
        action=f"leave.{payload.status.value}",
        entity_type="LeaveRequest",
        entity_id=leave.id,
        metadata={"note": payload.review_note, "previous_status": previous_status.value},
    )
    if replacement:
        if replacement.user:
            queue_system_notification(db, user=replacement.user, title="New duty",
                                      message=f"{duties[0].duty_type.value} on {leave.leave_date.isoformat()}.")
        db.flush()
        _, plan = scheduler.apply_edit(actor=current_user, **edit)
        if not plan["allowed"] or not plan["changed"]:
            db.rollback()
            raise HTTPException(409, "Coverage changed. Refresh the request.")
    else:
        db.commit()
    db.refresh(leave)
    return leave


@router.patch("/{leave_id}/cancel", response_model=LeaveRead)
def cancel_leave(leave_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(UserRole.DOCTOR))):
    doctor = db.query(Doctor).filter_by(user_id=user.id, is_active=True).with_for_update().first()
    leave = db.query(LeaveRequest).filter_by(id=leave_id, doctor_id=doctor.id).first() if doctor else None
    if not leave:
        raise HTTPException(404, "Request not found.")
    if leave.status != LeaveStatus.PENDING:
        raise HTTPException(409, "Only pending requests can be cancelled.")
    leave.status = LeaveStatus.CANCELLED
    leave.reviewed_at = utcnow()
    write_audit_log(db, actor=user, action="leave.cancelled", entity_type="LeaveRequest", entity_id=leave.id)
    db.commit()
    return leave


@router.get("/{leave_id}/coverage")
def coverage(leave_id: int, db: Session = Depends(get_db),
             _: User = Depends(require_roles(UserRole.ADMIN, UserRole.SUPER_ADMIN))):
    leave = db.get(LeaveRequest, leave_id)
    if not leave or leave.status != LeaveStatus.PENDING:
        raise HTTPException(409, "Refresh the pending requests.")
    scheduler = RosterScheduler(db)
    revision = scheduler.roster_revision(month=leave.leave_date.month, year=leave.leave_date.year)["revision"]
    duty = db.query(DutyAssignment).filter_by(doctor_id=leave.doctor_id, duty_date=leave.leave_date).first()
    if not duty:
        return {"duty": None, "candidates": []}
    candidates = scheduler.suggest_replacements(duty_date=duty.duty_date, duty_type=duty.duty_type,
                                               exclude_doctor_id=leave.doctor_id)
    return dict(duty=duty.duty_type, assignment_id=duty.id, expected_revision=revision, candidates=candidates)


@router.get("/conflicts", response_model=list[LeaveConflict])
def leave_conflicts(
    from_date: date | None = None,
    to_date: date | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[LeaveConflict]:
    query = (
        db.query(LeaveRequest, DutyAssignment)
        .join(
            DutyAssignment,
            (DutyAssignment.doctor_id == LeaveRequest.doctor_id)
            & (DutyAssignment.duty_date == LeaveRequest.leave_date),
        )
        .filter(LeaveRequest.status == LeaveStatus.APPROVED)
    )
    if from_date:
        query = query.filter(LeaveRequest.leave_date >= from_date)
    if to_date:
        query = query.filter(LeaveRequest.leave_date <= to_date)
    conflicts = []
    for leave, duty in query.all():
        conflicts.append(
            LeaveConflict(
                leave_id=leave.id,
                doctor_id=leave.doctor_id,
                doctor_name=leave.doctor.name,
                leave_date=leave.leave_date,
                duty_assignment_id=duty.id,
                duty_type=duty.duty_type.value,
            )
        )
    return conflicts
