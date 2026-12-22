"""Personal published schedules and consent-based duty exchanges."""

from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment
from app.models.enums import UserRole
from app.models.swap import SwapRequest
from app.models.user import User
from app.services.audit_service import write_audit_log
from app.services.notification_service import queue_system_notification
from app.services.roster_scheduler import RosterScheduler

router = APIRouter()
doctor_only = require_roles(UserRole.DOCTOR)
participants = require_roles(UserRole.DOCTOR, UserRole.ADMIN, UserRole.SUPER_ADMIN)
OPEN = ("pending", "accepted")


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Dhaka")).date()


def profile(user: User) -> Doctor:
    doctor = user.doctor_profile
    if not doctor or not doctor.is_active:
        raise HTTPException(403, "An active doctor profile is required.")
    return doctor


def slot(row: DutyAssignment) -> dict:
    return dict(
        id=row.id,
        date=row.duty_date.isoformat(),
        duty=row.duty_type.value,
        doctor_id=row.doctor_id,
        name=row.doctor.name,
    )


@router.get("/schedule")
def schedule(start: date | None = None, user: User = Depends(doctor_only), db: Session = Depends(get_db)):
    doctor = profile(user)
    current = today()
    start = start or current
    if not 2020 <= start.year <= 2100:
        raise HTTPException(422, "Choose a year between 2020 and 2100.")
    duties = db.query(DutyAssignment).filter_by(doctor_id=doctor.id).order_by(DutyAssignment.duty_date)
    upcoming = duties.filter(DutyAssignment.duty_date >= current).first()
    week = duties.filter(DutyAssignment.duty_date.between(start, start + timedelta(days=6))).all()
    return {
        "doctor_id": doctor.id,
        "today": current,
        "start": start,
        "upcoming": slot(upcoming) if upcoming else None,
        "week": [slot(row) for row in week],
    }


def active(row):
    return row and row.doctor.is_active and row.doctor.user and row.doctor.user.is_active


def fields(source, target):
    return dict(
        operation="swap",
        month=source.duty_date.month,
        year=source.duty_date.year,
        source_assignment_id=source.id,
        target_assignment_id=target.id,
    )


def eligible(scheduler, source, target):
    if source.doctor_id == target.doctor_id or not active(source) or not active(target):
        return False
    plan = scheduler.preview_edit(**fields(source, target))
    return plan["allowed"] and plan["changed"]


@router.get("/options")
def options(source_id: int, day: date, db: Session = Depends(get_db), user: User = Depends(doctor_only)):
    source = db.query(DutyAssignment).filter_by(id=source_id, doctor_id=profile(user).id).first()
    if not source or min(source.duty_date, day) < today():
        raise HTTPException(409, "Choose an upcoming duty and date.")
    scheduler = RosterScheduler(db)
    targets = db.query(DutyAssignment).filter_by(duty_date=day).order_by(DutyAssignment.id)
    return [slot(row) for row in targets if eligible(scheduler, source, row)]


def matches(snapshot, row):
    return bool(
        active(row)
        and row.duty_date >= today()
        and row.doctor_id == snapshot["doctor_id"]
        and row.duty_type.value == snapshot["duty"]
        and row.duty_date.isoformat() == snapshot["date"]
    )


def visible(db, user):
    query = db.query(SwapRequest)
    if user.role == UserRole.DOCTOR:
        own = profile(user).id
        return query.filter(or_(SwapRequest.requester_id == own, SwapRequest.recipient_id == own))
    return query


def summary(request, status=None):
    return dict(
        id=request.id,
        offered=request.offered,
        requested=request.requested,
        status=status or request.status,
        updated_at=request.updated_at,
    )


@router.get("/swaps")
def swaps(db: Session = Depends(get_db), user: User = Depends(participants)):
    requests = visible(db, user).order_by(SwapRequest.id.desc()).all()
    ids = {s["id"] for r in requests if r.status in OPEN for s in (r.offered, r.requested)}
    rows = {
        r.id: r
        for r in db.query(DutyAssignment)
        .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.user))
        .filter(DutyAssignment.id.in_(ids))
    }
    return [
        summary(
            r,
            "expired"
            if r.status in OPEN and any(not matches(s, rows.get(s["id"])) for s in (r.offered, r.requested))
            else r.status,
        )
        for r in requests
    ]


def record(db, user, request, recipients):
    write_audit_log(
        db, actor=user, action=f"swap.{request.status}", entity_type="SwapRequest", entity_id=request.id
    )
    for recipient in recipients:
        if recipient and recipient.is_active:
            queue_system_notification(
                db,
                user=recipient,
                title=f"Duty swap · {request.status}",
                message=f"{request.offered['date']} {request.offered['duty']} ↔ "
                f"{request.requested['date']} {request.requested['duty']}",
            )


class Offer(BaseModel):
    source_id: int
    target_id: int


def locked_pair(db, source_id, target_id):
    ids = [source_id, target_id]
    rows = db.query(DutyAssignment).filter(DutyAssignment.id.in_(ids)).all()
    if len(rows) != 2:
        raise HTTPException(409, "Duties changed. Refresh the schedule.")
    scheduler = RosterScheduler(db)
    scheduler._lock_revision_rows([(r.duty_date.month, r.duty_date.year) for r in rows])
    doctors = [r.doctor_id for r in rows]
    db.query(Doctor).filter(Doctor.id.in_(doctors)).order_by(
        Doctor.id
    ).populate_existing().with_for_update().all()
    current = {
        r.id: r for r in db.query(DutyAssignment).filter(DutyAssignment.id.in_(ids)).populate_existing()
    }
    if len(current) != 2 or any(r.duty_date < today() for r in current.values()):
        raise HTTPException(409, "The duty exchange has expired.")
    return scheduler, current[source_id], current[target_id]


@router.post("/swaps", status_code=201)
def propose(payload: Offer, user: User = Depends(doctor_only), db: Session = Depends(get_db)):
    me = profile(user)
    scheduler, source, target = locked_pair(db, payload.source_id, payload.target_id)
    if source.doctor_id != me.id:
        raise HTTPException(403, "You can only offer your own duty.")
    if not eligible(scheduler, source, target):
        raise HTTPException(409, "Choose another eligible exchange.")
    for request in visible(db, user).filter(SwapRequest.status.in_(OPEN)):
        a, b = (source, target) if request.requester_id == me.id else (target, source)
        if (
            matches(request.offered, a)
            and matches(request.requested, b)
            and request.offered["id"] == a.id
            and request.requested["id"] == b.id
        ):
            raise HTTPException(409, "This exchange is already pending.")
    request = SwapRequest(
        requester_id=me.id, recipient_id=target.doctor_id, offered=slot(source), requested=slot(target)
    )
    db.add(request)
    db.flush()
    record(db, user, request, [target.doctor.user])
    db.commit()
    return summary(request)


class Decision(BaseModel):
    action: Literal["accept", "decline", "cancel", "approve", "reject"]


@router.patch("/swaps/{swap_id}")
def respond(
    swap_id: int, payload: Decision, user: User = Depends(participants), db: Session = Depends(get_db)
):
    request = visible(db, user).filter_by(id=swap_id).with_for_update().first()
    if not request:
        raise HTTPException(404, "Exchange not found.")
    action = payload.action
    me = profile(user).id if user.role == UserRole.DOCTOR else None
    if action in ("accept", "decline"):
        allowed, states = me == request.recipient_id, ("pending",)
    elif action == "cancel":
        allowed, states = me == request.requester_id, OPEN
    else:
        allowed, states = me is None, ("accepted",)
    if not allowed:
        raise HTTPException(403, "This decision belongs to another participant.")
    if request.status not in states:
        raise HTTPException(409, "This decision is no longer available.")
    scheduler, source, target = locked_pair(db, request.offered["id"], request.requested["id"])
    if not matches(request.offered, source) or not matches(request.requested, target):
        raise HTTPException(409, "Assignments changed. This exchange has expired.")
    if action in ("accept", "approve") and not eligible(scheduler, source, target):
        raise HTTPException(409, "Eligibility changed. The roster has not been modified.")
    request.status = {
        "accept": "accepted",
        "decline": "declined",
        "cancel": "cancelled",
        "approve": "approved",
        "reject": "rejected",
    }[action]
    recipients = [source.doctor.user, target.doctor.user]
    if action == "accept":
        recipients.extend(db.query(User).filter(User.role.in_([UserRole.ADMIN, UserRole.SUPER_ADMIN])))
    record(db, user, request, recipients)
    if action == "approve":
        # The scheduler commits the decision, alerts, audit and both duties together.
        db.flush()
        _, plan = scheduler.apply_edit(
            actor=user, reason=f"Approved swap #{request.id}", **fields(source, target)
        )
        if not plan["allowed"] or not plan["changed"]:
            db.rollback()
            raise HTTPException(409, "The exchange could not be completed.")
    else:
        db.commit()
    return summary(request)
