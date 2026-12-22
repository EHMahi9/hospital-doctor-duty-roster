from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier, local

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.config import settings, validate_settings
from app.core.security import create_access_token, get_password_hash
from app.db.base import utcnow
from app.db.init_db import ensure_initial_data
from app.models.audit import AuditLog
from app.models.balance import BalanceLedger
from app.models.department import Department
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment, RosterRevision
from app.models.enums import DutyType, LeaveStatus, LeaveType, PreferredShift, ShiftType, UserRole
from app.models.invitation import Invitation
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.user import User
from app.services.analytics_service import calculate_monthly_summary, refresh_balance_ledgers
from app.services.roster_scheduler import RosterScheduler
from scripts import seed as seed_script


def _add_doctor(db, *, name, email, department, max_monthly_duty=31, weekly_off_day="Wednesday", is_active=True, user=None):
    doctor = Doctor(
        user_id=user.id if user else None,
        name=name,
        email=email,
        phone="+8801711000001",
        department_id=department.id,
        designation="Medical Officer",
        max_monthly_duty=max_monthly_duty,
        preferred_shift=PreferredShift.FLEXIBLE,
        weekly_off_day=weekly_off_day,
        is_active=is_active,
    )
    db.add(doctor)
    db.flush()
    return doctor


def seed_three_doctors(db):
    department = Department(name="Emergency", code="EMR")
    admin = User(
        email="admin@phase01.hospital",
        full_name="Admin Mahi",
        hashed_password=get_password_hash("AdminPhase01@123"),
        role=UserRole.ADMIN,
    )
    db.add_all([department, admin])
    db.flush()
    a = _add_doctor(db, name="Dr. A", email="a@phase01.hospital", department=department)
    b = _add_doctor(db, name="Dr. B", email="b@phase01.hospital", department=department)
    c = _add_doctor(db, name="Dr. C", email="c@phase01.hospital", department=department)
    db.commit()
    return admin, department, a, b, c


def edit_fields(scheduler, *, operation, month, year, **overrides):
    fields = {
        "operation": operation,
        "month": month,
        "year": year,
        "expected_revision": scheduler.roster_revision(month=month, year=year)["revision"],
        "expected_revisions": None,
        "doctor_id": None,
        "duty_date": None,
        "duty_type": None,
        "source_assignment_id": None,
        "target_assignment_id": None,
        "notes": None,
        "reason": None,
    }
    fields.update(overrides)
    return fields


def apply_edit(scheduler, actor, *, operation, month, year, **overrides):
    return scheduler.apply_edit(
        actor=actor,
        **edit_fields(scheduler, operation=operation, month=month, year=year, **overrides),
    )


def preview_edit(scheduler, *, operation, month, year, **overrides):
    return scheduler.preview_edit(
        **edit_fields(scheduler, operation=operation, month=month, year=year, **overrides)
    )


def seed_api_users(SessionLocal):
    db = SessionLocal()
    try:
        department = Department(name="Emergency", code="EMR")
        super_admin = User(
            email="super@phase01.hospital",
            full_name="Super Admin",
            hashed_password=get_password_hash("SuperPhase01@123"),
            role=UserRole.SUPER_ADMIN,
        )
        admin = User(
            email="admin@phase01.hospital",
            full_name="Admin",
            hashed_password=get_password_hash("AdminPhase01@123"),
            role=UserRole.ADMIN,
        )
        staff = User(
            email="staff@phase01.hospital",
            full_name="Staff",
            hashed_password=get_password_hash("StaffPhase01@123"),
            role=UserRole.STAFF,
        )
        db.add_all([department, super_admin, admin, staff])
        db.flush()
        doctor_user = User(
            email="doctor@phase01.hospital",
            full_name="Dr. Mahi",
            hashed_password=get_password_hash("DoctorPhase01@123"),
            role=UserRole.DOCTOR,
        )
        other_user = User(
            email="other@phase01.hospital",
            full_name="Dr. Other",
            hashed_password=get_password_hash("OtherPhase01@123"),
            role=UserRole.DOCTOR,
        )
        db.add_all([doctor_user, other_user])
        db.flush()
        doctor = _add_doctor(db, name="Dr. Mahi", email=doctor_user.email, department=department, user=doctor_user, weekly_off_day="Friday")
        other = _add_doctor(db, name="Dr. Other", email=other_user.email, department=department, user=other_user, weekly_off_day="Friday")
        zero_doctor = _add_doctor(db, name="Dr. Zero", email="zero@phase01.hospital", department=department, weekly_off_day="Friday")
        db.commit()
        return {
            "department_id": department.id,
            "super_admin": super_admin.id,
            "admin": admin.id,
            "staff": staff.id,
            "doctor_user": doctor_user.id,
            "doctor": doctor.id,
            "other": other.id,
            "zero_doctor": zero_doctor.id,
        }
    finally:
        db.close()


def auth_header(user_id: int, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, {"role": role.value})
    return {"Authorization": f"Bearer {token}"}


def test_r01_forced_override_is_rejected_and_originals_survive(db_session):
    admin, _, _, b, c = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)

    _, plan1 = apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=b.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert plan1["allowed"]
    _, plan2 = apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=c.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    assert plan2["allowed"]
    before = db_session.query(DutyAssignment).order_by(DutyAssignment.id.asc()).all()
    assert len(before) == 2

    assignment, conflicts = scheduler.manual_override(
        doctor_id=b.id,
        duty_date=date(2027, 1, 2),
        duty_type=DutyType.EMERGENCY_NIGHT,
        notes=None,
        force=True,
        actor=admin,
    )
    assert assignment is None
    assert conflicts[0]["code"] == "FORCE_DISABLED"
    after = db_session.query(DutyAssignment).order_by(DutyAssignment.id.asc()).all()
    assert [(row.doctor_id, row.duty_type) for row in after] == [(b.id, DutyType.EMERGENCY_MORNING), (c.id, DutyType.EMERGENCY_NIGHT)]

    # blocked assign and replace never delete existing duties
    _, blocked_assign = apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=b.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    assert not blocked_assign["allowed"]
    assert any(item["code"] == "SLOT_ALREADY_FILLED" for item in blocked_assign["conflicts"])

    night_source = db_session.query(DutyAssignment).filter(DutyAssignment.duty_type == DutyType.EMERGENCY_NIGHT).one()
    _, blocked_replace = apply_edit(
        scheduler, admin, operation="replace", month=1, year=2027,
        source_assignment_id=night_source.id, doctor_id=b.id,
    )
    assert not blocked_replace["allowed"]
    assert any(item["code"] == "DOUBLE_DUTY" for item in blocked_replace["conflicts"])
    assert db_session.query(DutyAssignment).count() == 2


def test_r01_swap_move_preview_noop_and_audit(db_session):
    admin, _, _, b, c = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=b.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=c.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_NIGHT)
    morning = db_session.query(DutyAssignment).filter(DutyAssignment.duty_type == DutyType.EMERGENCY_MORNING).one()
    night = db_session.query(DutyAssignment).filter(DutyAssignment.duty_type == DutyType.EMERGENCY_NIGHT).one()
    revision_before = scheduler.roster_revision(month=1, year=2027)["revision"]

    preview = preview_edit(
        scheduler, operation="swap", month=1, year=2027,
        source_assignment_id=morning.id, target_assignment_id=night.id,
    )
    assert preview["allowed"] and preview["changed"]
    assert db_session.query(DutyAssignment).count() == 2

    _, swapped = apply_edit(
        scheduler, admin, operation="swap", month=1, year=2027,
        source_assignment_id=morning.id, target_assignment_id=night.id, reason="Coverage swap",
    )
    assert swapped["allowed"] and swapped["changed"]
    assert swapped["resulting_revisions"]["2027-01"] == revision_before + 1
    rows = db_session.query(DutyAssignment).order_by(DutyAssignment.duty_date.asc(), DutyAssignment.duty_type.asc()).all()
    by_type = {row.duty_type: row.doctor_id for row in rows}
    assert by_type == {DutyType.EMERGENCY_MORNING: c.id, DutyType.EMERGENCY_NIGHT: b.id}
    audit = db_session.query(AuditLog).filter(AuditLog.action == "roster.swap").one()
    assert audit.metadata_json["reason"] == "Coverage swap"
    assert len(audit.metadata_json["before"]) == 2 and len(audit.metadata_json["after"]) == 2

    # move C's morning duty to Jan 3; preview reports the gap, apply updates only that row
    moved_row = db_session.query(DutyAssignment).filter(DutyAssignment.duty_type == DutyType.EMERGENCY_MORNING).one()
    move_preview = preview_edit(
        scheduler, operation="move", month=1, year=2027,
        source_assignment_id=moved_row.id, duty_date=date(2027, 1, 3), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert move_preview["allowed"] and move_preview["changed"]
    assert move_preview["resulting_gaps"][0]["duty_date"] == "2027-01-02"
    _, moved = apply_edit(
        scheduler, admin, operation="move", month=1, year=2027,
        source_assignment_id=moved_row.id, duty_date=date(2027, 1, 3), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert moved["allowed"] and moved["changed"]
    assert db_session.query(DutyAssignment).count() == 2
    relocated = db_session.query(DutyAssignment).filter(DutyAssignment.id == moved_row.id).one()
    assert relocated.duty_date == date(2027, 1, 3) and relocated.doctor_id == c.id
    assert db_session.query(DutyAssignment).filter(DutyAssignment.duty_date == date(2027, 1, 2), DutyAssignment.duty_type == DutyType.EMERGENCY_MORNING).one_or_none() is None

    # no-op does not bump revision
    rev_before_noop = scheduler.roster_revision(month=1, year=2027)["revision"]
    _, noop = apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=c.id, duty_date=date(2027, 1, 3), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert noop["allowed"] and not noop["changed"]
    assert scheduler.roster_revision(month=1, year=2027)["revision"] == rev_before_noop


def test_r01_stale_revision_and_cancelled_preview_write_nothing(db_session):
    admin, _, _, b, c = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=b.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING)

    stale_fields = edit_fields(
        scheduler, operation="assign", month=1, year=2027,
        expected_revision=0, doctor_id=c.id, duty_date=date(2027, 1, 3), duty_type=DutyType.EMERGENCY_MORNING,
    )
    stale_preview = scheduler.preview_edit(**stale_fields)
    assert not stale_preview["allowed"]
    assert any(item["code"] == "STALE_REVISION" for item in stale_preview["conflicts"])
    assignments, stale_apply = scheduler.apply_edit(actor=admin, **stale_fields)
    assert not stale_apply["allowed"] and not assignments
    assert db_session.query(DutyAssignment).count() == 1

    # a valid preview alone must not write anything
    preview = preview_edit(
        scheduler, operation="assign", month=1, year=2027,
        doctor_id=c.id, duty_date=date(2027, 1, 3), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert preview["allowed"] and preview["changed"]
    assert db_session.query(DutyAssignment).count() == 1
    assert scheduler.roster_revision(month=1, year=2027)["revision"] == 1


def test_r03_cross_month_night_adjacency_both_directions_and_leap_day(db_session):
    admin, _, a, _, _ = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)

    # creating Dec 31 night first must block Jan 1 night via edit
    apply_edit(
        scheduler, admin, operation="assign", month=12, year=2026,
        doctor_id=a.id, duty_date=date(2026, 12, 31), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    _, blocked = apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=a.id, duty_date=date(2027, 1, 1), duty_type=DutyType.INDOOR_NIGHT,
    )
    assert not blocked["allowed"]
    assert any(item["code"] == "CONSECUTIVE_NIGHT" for item in blocked["conflicts"])

    # direct insert reproduces existing bad data; conflict scan flags the pair once from both sides
    jan_night = DutyAssignment(
        doctor_id=a.id, duty_date=date(2027, 1, 1), duty_type=DutyType.INDOOR_NIGHT,
        shift=ShiftType.NIGHT, source="manual", is_manual_override=True,
    )
    db_session.add(jan_night)
    db_session.commit()
    jan_conflicts = [item for item in scheduler.detect_conflicts(month=1, year=2027) if item["code"] == "CONSECUTIVE_NIGHT"]
    dec_conflicts = [item for item in scheduler.detect_conflicts(month=12, year=2026) if item["code"] == "CONSECUTIVE_NIGHT"]
    assert len(jan_conflicts) == 1
    assert len(dec_conflicts) == 1

    # opposite direction: Jan 1 exists, Dec 31 assignment must be rejected
    db_session.query(DutyAssignment).filter(DutyAssignment.doctor_id == a.id).delete()
    db_session.commit()
    apply_edit(
        scheduler, admin, operation="assign", month=1, year=2027,
        doctor_id=a.id, duty_date=date(2027, 1, 1), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    _, blocked_dec = apply_edit(
        scheduler, admin, operation="assign", month=12, year=2026,
        doctor_id=a.id, duty_date=date(2026, 12, 31), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    assert not blocked_dec["allowed"]
    assert any(item["code"] == "CONSECUTIVE_NIGHT" for item in blocked_dec["conflicts"])

    # leap day boundary
    db_session.query(DutyAssignment).filter(DutyAssignment.doctor_id == a.id).delete()
    db_session.commit()
    db_session.add_all(
        [
            DutyAssignment(doctor_id=a.id, duty_date=date(2028, 2, 28), duty_type=DutyType.EMERGENCY_NIGHT, shift=ShiftType.NIGHT, source="manual", is_manual_override=True),
            DutyAssignment(doctor_id=a.id, duty_date=date(2028, 2, 29), duty_type=DutyType.INDOOR_NIGHT, shift=ShiftType.NIGHT, source="manual", is_manual_override=True),
        ]
    )
    db_session.commit()
    leap_conflicts = [item for item in scheduler.detect_conflicts(month=2, year=2028) if item["code"] == "CONSECUTIVE_NIGHT"]
    assert len(leap_conflicts) == 1


def test_r03_inactive_doctor_conflict_and_edit_block(db_session):
    admin, _, a, b, _ = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=b.id, duty_date=date(2027, 1, 5), duty_type=DutyType.EMERGENCY_MORNING)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=a.id, duty_date=date(2027, 1, 4), duty_type=DutyType.EMERGENCY_MORNING)
    source = db_session.query(DutyAssignment).filter(DutyAssignment.doctor_id == b.id).one()

    a.is_active = False
    db_session.commit()
    conflicts = scheduler.detect_conflicts(month=1, year=2027)
    assert any(item["code"] == "DOCTOR_INACTIVE" and item["doctor_id"] == a.id for item in conflicts)

    _, blocked = apply_edit(
        scheduler, admin, operation="replace", month=1, year=2027,
        source_assignment_id=source.id, doctor_id=a.id,
    )
    assert not blocked["allowed"]
    assert any(item["code"] == "DOCTOR_INACTIVE" for item in blocked["conflicts"])
    suggestions = scheduler.suggest_replacements(duty_date=date(2027, 1, 6), duty_type=DutyType.EMERGENCY_MORNING, limit=20)
    assert a.id not in {item["doctor_id"] for item in suggestions}


def test_r03_cap_boundary_weekly_off_and_leave_blockers(db_session):
    admin, department, a, b, _ = seed_three_doctors(db_session)
    capped = _add_doctor(db_session, name="Dr. Cap", email="cap@phase01.hospital", department=department, max_monthly_duty=1, weekly_off_day="Saturday")
    db_session.commit()
    scheduler = RosterScheduler(db_session)

    _, first_cap = apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=capped.id, duty_date=date(2027, 1, 4), duty_type=DutyType.EMERGENCY_MORNING)
    assert first_cap["allowed"]
    _, overloaded = apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=capped.id, duty_date=date(2027, 1, 5), duty_type=DutyType.EMERGENCY_MORNING)
    assert not overloaded["allowed"]
    assert any(item["code"] == "OVERLOADED" for item in overloaded["conflicts"])

    # moving the only duty within the same month is allowed (source excluded from cap count)
    source = db_session.query(DutyAssignment).filter(DutyAssignment.doctor_id == capped.id).one()
    _, moved = apply_edit(
        scheduler, admin, operation="move", month=1, year=2027,
        source_assignment_id=source.id, duty_date=date(2027, 1, 7), duty_type=DutyType.EMERGENCY_MORNING,
    )
    assert moved["allowed"] and moved["changed"]

    # a duty in another month does not count toward January cap
    other = _add_doctor(db_session, name="Dr. Dec", email="dec@phase01.hospital", department=department, max_monthly_duty=1, weekly_off_day="Saturday")
    db_session.commit()
    apply_edit(scheduler, admin, operation="assign", month=12, year=2026, doctor_id=other.id, duty_date=date(2026, 12, 8), duty_type=DutyType.EMERGENCY_MORNING)
    _, jan_ok = apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=other.id, duty_date=date(2027, 1, 12), duty_type=DutyType.EMERGENCY_MORNING)
    assert jan_ok["allowed"] and jan_ok["changed"]

    # weekly off (Jan 6 2027 is Wednesday for doctor a) and approved leave
    _, weekly_off = apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=a.id, duty_date=date(2027, 1, 6), duty_type=DutyType.EMERGENCY_MORNING)
    assert not weekly_off["allowed"]
    assert any(item["code"] == "WEEKLY_OFF" for item in weekly_off["conflicts"])

    db_session.add(LeaveRequest(doctor_id=b.id, leave_date=date(2027, 1, 8), leave_type=LeaveType.CASUAL, reason="Family event", status=LeaveStatus.APPROVED))
    db_session.commit()
    _, on_leave = apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=b.id, duty_date=date(2027, 1, 8), duty_type=DutyType.EMERGENCY_MORNING)
    assert not on_leave["allowed"]
    assert any(item["code"] == "ON_LEAVE" for item in on_leave["conflicts"])


def test_r03_suggestions_exclude_cross_month_night_adjacent_doctor(db_session):
    admin, _, a, _, _ = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)
    apply_edit(
        scheduler, admin, operation="assign", month=12, year=2026,
        doctor_id=a.id, duty_date=date(2026, 12, 31), duty_type=DutyType.EMERGENCY_NIGHT,
    )
    candidates = scheduler.suggest_replacements(duty_date=date(2027, 1, 1), duty_type=DutyType.EMERGENCY_NIGHT, limit=20)
    assert a.id not in {item["doctor_id"] for item in candidates}


def test_r06_summary_ledger_zero_duty_and_stale_cleanup(db_session):
    admin, department, a, _, c = seed_three_doctors(db_session)
    zero = _add_doctor(db_session, name="Dr. Zero", email="zero@phase01.hospital", department=department)
    db_session.commit()
    scheduler = RosterScheduler(db_session)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=a.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=c.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_NIGHT)

    summary = calculate_monthly_summary(db_session, 1, 2027)
    by_id = {row["doctor_id"]: row for row in summary["by_doctor"]}
    assert zero.id in by_id and by_id[zero.id]["total"] == 0

    refresh_balance_ledgers(db_session, 1, 2027)
    db_session.commit()
    ledger_zero = db_session.query(BalanceLedger).filter(BalanceLedger.doctor_id == zero.id, BalanceLedger.month == 1, BalanceLedger.year == 2027).one()
    assert ledger_zero.total_duties == 0

    # stale row from a removed duty is recomputed to zero
    db_session.query(DutyAssignment).filter(DutyAssignment.doctor_id == c.id).delete()
    db_session.commit()
    refresh_balance_ledgers(db_session, 1, 2027)
    db_session.commit()
    ledger_c = db_session.query(BalanceLedger).filter(BalanceLedger.doctor_id == c.id, BalanceLedger.month == 1, BalanceLedger.year == 2027).one()
    assert ledger_c.total_duties == 0 and ledger_c.night_count == 0


def test_r06_balance_ledger_rejects_unknown_doctor(db_session):
    db_session.add(BalanceLedger(doctor_id=9999, month=1, year=2027, total_duties=5))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_r06_balance_ledger_get_is_read_only(api_env):
    client, SessionLocal = api_env
    ids = seed_api_users(SessionLocal)
    db = SessionLocal()
    try:
        db.add(BalanceLedger(doctor_id=ids["zero_doctor"], month=1, year=2027, total_duties=99))
        db.commit()
        before_count = db.query(BalanceLedger).count()
    finally:
        db.close()

    headers = auth_header(ids["admin"], UserRole.ADMIN)
    response = client.get("/api/analytics/balance-ledger", params={"month": 1, "year": 2027}, headers=headers)
    assert response.status_code == 200
    rows = {row["doctor_id"]: row for row in response.json()}
    assert rows[ids["zero_doctor"]]["total_duties"] == 0
    db = SessionLocal()
    try:
        assert db.query(BalanceLedger).count() == before_count
        stale = db.query(BalanceLedger).filter(BalanceLedger.doctor_id == ids["zero_doctor"]).one()
        assert stale.total_duties == 99
    finally:
        db.close()


def test_r03_leave_transitions_and_conflict_are_structured(api_env):
    client, SessionLocal = api_env
    ids = seed_api_users(SessionLocal)
    admin_headers = auth_header(ids["admin"], UserRole.ADMIN)
    doctor_headers = auth_header(ids["doctor_user"], UserRole.DOCTOR)
    leave_date = date(2027, 1, 5)

    response = client.post(
        "/api/leaves",
        json={"doctor_id": ids["doctor"], "leave_date": leave_date.isoformat(), "leave_type": "casual", "reason": "Synthetic leave"},
        headers=doctor_headers,
    )
    assert response.status_code == 201
    leave_id = response.json()["id"]

    db = SessionLocal()
    try:
        db.add(
            DutyAssignment(
                doctor_id=ids["doctor"], duty_date=leave_date, duty_type=DutyType.EMERGENCY_MORNING,
                shift=ShiftType.MORNING, source="manual", is_manual_override=True,
            )
        )
        db.commit()
    finally:
        db.close()

    blocked = client.patch(f"/api/leaves/{leave_id}/decision", json={"status": "approved"}, headers=admin_headers)
    assert blocked.status_code == 409
    detail = blocked.json()["detail"]
    assert detail["code"] == "DUTY_CONFLICT"
    assert detail["affected_duties"][0]["duty_date"] == leave_date.isoformat()

    db = SessionLocal()
    try:
        assert db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).one().status == LeaveStatus.PENDING
        assert db.query(Notification).count() == 0
        db.query(DutyAssignment).filter(DutyAssignment.doctor_id == ids["doctor"], DutyAssignment.duty_date == leave_date).delete()
        db.commit()
    finally:
        db.close()

    approved = client.patch(f"/api/leaves/{leave_id}/decision", json={"status": "approved", "review_note": "Covered"}, headers=admin_headers)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    repeat = client.patch(f"/api/leaves/{leave_id}/decision", json={"status": "rejected"}, headers=admin_headers)
    assert repeat.status_code == 409
    assert repeat.json()["detail"]["code"] == "ALREADY_DECIDED"
    db = SessionLocal()
    try:
        assert db.query(Notification).count() == 1
    finally:
        db.close()

    pending_decision = client.patch(f"/api/leaves/{leave_id}/decision", json={"status": "pending"}, headers=admin_headers)
    assert pending_decision.status_code == 422


def test_r05_public_registration_disabled_and_invitation_flow(api_env):
    client, SessionLocal = api_env
    ids = seed_api_users(SessionLocal)
    admin_headers = auth_header(ids["admin"], UserRole.ADMIN)
    super_headers = auth_header(ids["super_admin"], UserRole.SUPER_ADMIN)

    register = client.post(
        "/api/auth/register",
        json={"email": "new@phase01.hospital", "full_name": "New Staff", "password": "Synthetic@123", "account_type": "staff"},
    )
    assert register.status_code == 403

    forbidden_invite = client.post(
        "/api/auth/invitations",
        json={"email": "newadmin@phase01.hospital", "role": "admin"},
        headers=admin_headers,
    )
    assert forbidden_invite.status_code == 403

    invite = client.post(
        "/api/auth/invitations",
        json={"email": "newstaff@phase01.hospital", "role": "staff", "expires_hours": 24},
        headers=admin_headers,
    )
    assert invite.status_code == 201
    raw_token = invite.json()["invite_token"]
    assert raw_token
    db = SessionLocal()
    try:
        invitation = db.query(Invitation).filter(Invitation.email == "newstaff@phase01.hospital").one()
        assert invitation.token_hash != raw_token and len(invitation.token_hash) == 64
    finally:
        db.close()

    accepted = client.post(
        "/api/auth/accept-invitation",
        json={"token": raw_token, "password": "Synthetic@123", "full_name": "New Staff"},
    )
    assert accepted.status_code == 201
    assert accepted.json()["user"]["role"] == "staff"
    reused = client.post("/api/auth/accept-invitation", json={"token": raw_token, "password": "Synthetic@123"})
    assert reused.status_code == 404

    duplicate = client.post("/api/auth/invitations", json={"email": "newstaff@phase01.hospital", "role": "staff"}, headers=admin_headers)
    assert duplicate.status_code == 409

    expiring = client.post("/api/auth/invitations", json={"email": "expired@phase01.hospital", "role": "staff"}, headers=admin_headers)
    db = SessionLocal()
    try:
        row = db.query(Invitation).filter(Invitation.email == "expired@phase01.hospital").one()
        row.expires_at = utcnow() - timedelta(hours=1)
        db.commit()
    finally:
        db.close()
    expired = client.post("/api/auth/accept-invitation", json={"token": expiring.json()["invite_token"], "password": "Synthetic@123"})
    assert expired.status_code == 410

    doctor_invite = client.post(
        "/api/auth/invitations",
        json={"email": "zero@phase01.hospital", "role": "doctor", "doctor_id": ids["zero_doctor"]},
        headers=admin_headers,
    )
    assert doctor_invite.status_code == 201
    linked = client.post("/api/auth/accept-invitation", json={"token": doctor_invite.json()["invite_token"], "password": "Synthetic@123"})
    assert linked.status_code == 201
    assert linked.json()["user"]["role"] == "doctor"
    db = SessionLocal()
    try:
        assert db.query(Doctor).filter(Doctor.id == ids["zero_doctor"]).one().user_id == linked.json()["user"]["id"]
    finally:
        db.close()

    super_invite = client.post(
        "/api/auth/invitations",
        json={"email": "newadmin@phase01.hospital", "role": "admin"},
        headers=super_headers,
    )
    assert super_invite.status_code == 201

    admin_create_admin = client.post(
        "/api/auth/users",
        json={"email": "badadmin@phase01.hospital", "full_name": "Bad Admin", "password": "Synthetic@123", "role": "admin"},
        headers=admin_headers,
    )
    assert admin_create_admin.status_code == 403
    admin_create_staff = client.post(
        "/api/auth/users",
        json={"email": "staff2@phase01.hospital", "full_name": "Staff Two", "password": "Synthetic@123", "role": "staff"},
        headers=admin_headers,
    )
    assert admin_create_staff.status_code == 201


def test_r05_role_boundaries_and_minimal_projections(api_env):
    client, SessionLocal = api_env
    ids = seed_api_users(SessionLocal)
    admin_headers = auth_header(ids["admin"], UserRole.ADMIN)
    super_headers = auth_header(ids["super_admin"], UserRole.SUPER_ADMIN)
    staff_headers = auth_header(ids["staff"], UserRole.STAFF)
    doctor_headers = auth_header(ids["doctor_user"], UserRole.DOCTOR)

    db = SessionLocal()
    try:
        db.add_all(
            [
                DutyAssignment(doctor_id=ids["doctor"], duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING, shift=ShiftType.MORNING, source="manual", is_manual_override=True),
                DutyAssignment(doctor_id=ids["other"], duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_NIGHT, shift=ShiftType.NIGHT, source="manual", is_manual_override=True),
            ]
        )
        db.commit()
    finally:
        db.close()

    assert client.get("/api/doctors", headers=staff_headers).status_code == 403
    assert client.get("/api/doctors", headers=doctor_headers).status_code == 403
    assert client.get("/api/doctors", headers=admin_headers).status_code == 200
    assert client.get(f"/api/doctors/{ids['doctor']}", headers=doctor_headers).status_code == 200
    assert client.get(f"/api/doctors/{ids['other']}", headers=doctor_headers).status_code == 403
    assert client.get(f"/api/doctors/{ids['doctor']}", headers=staff_headers).status_code == 403

    staff_roster = client.get("/api/roster", params={"month": 1, "year": 2027}, headers=staff_headers)
    assert staff_roster.status_code == 200
    staff_rows = staff_roster.json()
    assert len(staff_rows) == 2
    assert all(row["doctor"]["email"] is None and row["doctor"]["phone"] is None for row in staff_rows)

    doctor_roster = client.get("/api/roster", params={"month": 1, "year": 2027}, headers=doctor_headers)
    assert doctor_roster.status_code == 200
    doctor_rows = doctor_roster.json()
    assert len(doctor_rows) == 1 and doctor_rows[0]["doctor_id"] == ids["doctor"]

    admin_roster = client.get("/api/roster", params={"month": 1, "year": 2027}, headers=admin_headers)
    assert admin_roster.status_code == 200
    assert admin_roster.json()[0]["doctor"]["email"] is not None

    denied_admin_only = [
        ("get", "/api/roster/conflicts", {"month": 1, "year": 2027}),
        ("get", "/api/roster/summary", {"month": 1, "year": 2027}),
        ("get", "/api/roster/replacements", {"duty_date": "2027-01-03", "duty_type": "Emergency Morning"}),
        ("get", "/api/roster/whatsapp-digest", {"target_date": "2027-01-02"}),
        ("get", "/api/roster/export.xlsx", {"month": 1, "year": 2027}),
        ("get", "/api/roster/export.pdf", {"month": 1, "year": 2027}),
        ("get", "/api/analytics/overview", {"month": 1, "year": 2027}),
        ("get", "/api/analytics/balance-ledger", {"month": 1, "year": 2027}),
    ]
    for method, path, params in denied_admin_only:
        response = getattr(client, method)(path, params=params, headers=staff_headers)
        assert response.status_code == 403, path

    digest = client.get("/api/roster/whatsapp-digest", params={"target_date": "2027-01-02"}, headers=admin_headers)
    assert digest.status_code == 200
    assert "+8801711000001" not in digest.json()["message"]

    assert client.get("/api/audit", headers=admin_headers).status_code == 403
    assert client.get("/api/audit", headers=super_headers).status_code == 200


def test_r05_doctor_deactivation_requires_confirmation_and_disables_login(api_env):
    client, SessionLocal = api_env
    ids = seed_api_users(SessionLocal)
    admin_headers = auth_header(ids["admin"], UserRole.ADMIN)
    future_date = date.today() + timedelta(days=7)

    db = SessionLocal()
    try:
        db.add(
            DutyAssignment(
                doctor_id=ids["doctor"], duty_date=future_date, duty_type=DutyType.EMERGENCY_MORNING,
                shift=ShiftType.MORNING, source="manual", is_manual_override=True,
            )
        )
        db.commit()
    finally:
        db.close()

    blocked = client.patch(f"/api/doctors/{ids['doctor']}", json={"is_active": False}, headers=admin_headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "FUTURE_DUTIES_EXIST"
    assert blocked.json()["detail"]["affected_duties"][0]["duty_date"] == future_date.isoformat()
    delete_blocked = client.delete(f"/api/doctors/{ids['doctor']}", headers=admin_headers)
    assert delete_blocked.status_code == 409

    confirmed = client.patch(
        f"/api/doctors/{ids['doctor']}",
        params={"confirm_deactivation": True},
        json={"is_active": False},
        headers=admin_headers,
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["is_active"] is False
    login = client.post("/api/auth/login", json={"email": "doctor@phase01.hospital", "password": "DoctorPhase01@123"})
    assert login.status_code == 403


def test_r05_production_settings_and_startup_are_safe(monkeypatch, db_session):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "secret_key", "short")
    monkeypatch.setattr(settings, "backend_cors_origin_regex", "")
    monkeypatch.setattr(settings, "allow_public_registration", False)
    with pytest.raises(RuntimeError):
        validate_settings()

    monkeypatch.setattr(settings, "secret_key", "a-strong-production-secret-key-0123456789")
    monkeypatch.setattr(settings, "backend_cors_origins", "https://roster.example.com")
    validate_settings()
    monkeypatch.setattr(settings, "allow_public_registration", True)
    with pytest.raises(RuntimeError):
        validate_settings()
    monkeypatch.setattr(settings, "allow_public_registration", False)
    monkeypatch.setattr(settings, "backend_cors_origin_regex", r"https://.*\.vercel\.app")
    with pytest.raises(RuntimeError):
        validate_settings()

    ensure_initial_data(db_session)
    assert db_session.query(Department).count() == 8
    assert db_session.query(User).count() == 0

    monkeypatch.setattr(settings, "default_admin_email", None)
    monkeypatch.setattr(settings, "default_admin_password", None)
    with pytest.raises(RuntimeError):
        seed_script.upsert_admin(db_session)


def test_r02_generation_impact_reports_full_month_scope(db_session):
    admin, _, a, b, _ = seed_three_doctors(db_session)
    scheduler = RosterScheduler(db_session)
    apply_edit(scheduler, admin, operation="assign", month=1, year=2027, doctor_id=a.id, duty_date=date(2027, 1, 2), duty_type=DutyType.EMERGENCY_MORNING)
    # manual assignment added via apply_edit; auto assignment inserted directly
    db_session.add(
        DutyAssignment(
            doctor_id=b.id, duty_date=date(2027, 1, 3), duty_type=DutyType.OUTDOOR,
            shift=ShiftType.OUTDOOR, source="auto", is_manual_override=False,
        )
    )
    db_session.commit()
    impact = scheduler.generation_impact(month=1, year=2027)
    assert impact["total_slots"] == 31 * 6
    assert impact["total_assignments"] == 2
    assert impact["manual_overrides"] == 1
    assert impact["auto_assignments"] == 1
    assert impact["would_remove"] == 1
    assert impact["preserved_manual"] == 1
    assert impact["vacant_slots"] == impact["total_slots"] - 2


@pytest.mark.parametrize("preset_revision", [False, True])
def test_r01_concurrent_first_edits_are_serialized_on_postgres(postgres_app_env, monkeypatch, preset_revision):
    app, SessionLocal = postgres_app_env
    ids = seed_api_users(SessionLocal)
    db = SessionLocal()
    try:
        second_admin = User(
            email="admin2@phase01.hospital",
            full_name="Admin Two",
            hashed_password=get_password_hash("AdminPhase01@456"),
            role=UserRole.ADMIN,
        )
        db.add(second_admin)
        if preset_revision:
            db.add(RosterRevision(month=1, year=2027, revision=0))
        db.commit()
        second_admin_id = second_admin.id
    finally:
        db.close()

    payloads = [
        {
            "operation": "assign",
            "month": 1,
            "year": 2027,
            "expected_revision": 0,
            "doctor_id": ids["doctor"],
            "duty_date": "2027-01-02",
            "duty_type": "Emergency Morning",
            "notes": "Concurrent first edit A",
        },
        {
            "operation": "assign",
            "month": 1,
            "year": 2027,
            "expected_revision": 0,
            "doctor_id": ids["other"],
            "duty_date": "2027-01-02",
            "duty_type": "Emergency Night",
            "notes": "Concurrent first edit B",
        },
    ]
    headers = [
        auth_header(ids["admin"], UserRole.ADMIN),
        auth_header(second_admin_id, UserRole.ADMIN),
    ]

    # Force both transactions to reach revision locking together before either writes.
    barrier = Barrier(2)
    thread_state = local()
    original_lock = RosterScheduler._lock_revision_rows

    def synchronized_lock(self, periods):
        if not getattr(thread_state, "waited", False):
            thread_state.waited = True
            barrier.wait(timeout=15)
        return original_lock(self, periods)

    monkeypatch.setattr(RosterScheduler, "_lock_revision_rows", synchronized_lock)

    def send(index):
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post("/api/roster/edits", json=payloads[index], headers=headers[index])

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, [0, 1]))

    assert sorted(response.status_code for response in responses) == [200, 409]
    success = next(response for response in responses if response.status_code == 200)
    conflict = next(response for response in responses if response.status_code == 409)
    assert success.json()["changed"] is True
    assert success.json()["revisions"]["2027-01"] == 1

    detail = conflict.json()["detail"]
    assert detail["conflicts"][0]["code"] == "STALE_REVISION"
    assert detail["conflicts"][0]["expected_revision"] == 0
    assert detail["conflicts"][0]["current_revision"] == 1
    assert detail["current_revisions"]["2027-01"] == 1

    db = SessionLocal()
    try:
        assignments = db.query(DutyAssignment).filter(
            DutyAssignment.duty_date >= date(2027, 1, 1),
            DutyAssignment.duty_date <= date(2027, 1, 31),
        ).all()
        assert len(assignments) == 1
        revisions = db.query(RosterRevision).filter(
            RosterRevision.month == 1, RosterRevision.year == 2027
        ).all()
        assert len(revisions) == 1 and revisions[0].revision == 1
        audits = db.query(AuditLog).filter(AuditLog.action == "roster.assign").all()
        assert len(audits) == 1
        assert audits[0].metadata_json["affected_months"][0]["revision"] == 1
        before_assignments = len(assignments)
        before_audits = len(audits)
    finally:
        db.close()

    preview_payload = {
        "operation": "assign",
        "month": 1,
        "year": 2027,
        "expected_revision": 1,
        "doctor_id": ids["zero_doctor"],
        "duty_date": "2027-01-03",
        "duty_type": "Outdoor",
    }
    with TestClient(app, raise_server_exceptions=False) as client:
        preview = client.post("/api/roster/edits/preview", json=preview_payload, headers=headers[0])
    assert preview.status_code == 200
    assert preview.json()["allowed"] is True and preview.json()["changed"] is True

    db = SessionLocal()
    try:
        assert db.query(DutyAssignment).filter(
            DutyAssignment.duty_date >= date(2027, 1, 1),
            DutyAssignment.duty_date <= date(2027, 1, 31),
        ).count() == before_assignments
        assert db.query(RosterRevision).filter(
            RosterRevision.month == 1, RosterRevision.year == 2027
        ).one().revision == 1
        assert db.query(AuditLog).filter(AuditLog.action == "roster.assign").count() == before_audits
    finally:
        db.close()
