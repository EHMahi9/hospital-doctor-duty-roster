from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier, local

from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.models.audit import AuditLog
from app.models.department import Department
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment, RosterRevision
from app.models.enums import DutyType, LeaveStatus, LeaveType, PreferredShift, ShiftType, UserRole
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.roster_publication import RosterDraftAssignment, RosterVersion
from app.models.user import User
from app.services.roster_scheduler import RosterScheduler

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _auth_header(user_id: int, role: UserRole) -> dict[str, str]:
    token = create_access_token(user_id, {"role": role.value})
    return {"Authorization": f"Bearer {token}"}


def seed_phase02_users(SessionLocal, *, doctor_count: int = 12, max_monthly_duty: int = 31):
    db = SessionLocal()
    try:
        department = Department(name="Emergency", code="EMR")
        password_hash = get_password_hash("Phase02@12345")
        admin = User(
            email="admin@phase02.hospital",
            full_name="Admin Phase02",
            hashed_password=password_hash,
            role=UserRole.ADMIN,
        )
        staff = User(
            email="staff@phase02.hospital",
            full_name="Staff Phase02",
            hashed_password=password_hash,
            role=UserRole.STAFF,
        )
        doctor_user = User(
            email="doctor@phase02.hospital",
            full_name="Dr. Phase02 One",
            hashed_password=password_hash,
            role=UserRole.DOCTOR,
        )
        db.add_all([department, admin, staff, doctor_user])
        db.flush()

        doctor_ids = []
        for index in range(doctor_count):
            doctor = Doctor(
                user_id=doctor_user.id if index == 0 else None,
                name=f"Dr. Phase02 {index + 1}",
                email=f"doctor{index + 1}@phase02.hospital",
                phone=f"+880171100{index:04d}",
                department_id=department.id,
                designation="Medical Officer",
                max_monthly_duty=max_monthly_duty,
                preferred_shift=PreferredShift.FLEXIBLE,
                weekly_off_day=WEEKDAYS[index % len(WEEKDAYS)],
                is_active=True,
            )
            db.add(doctor)
            db.flush()
            doctor_ids.append(doctor.id)
        db.commit()
        return {
            "department_id": department.id,
            "admin": admin.id,
            "staff": staff.id,
            "doctor_user": doctor_user.id,
            "doctor_ids": doctor_ids,
        }
    finally:
        db.close()


def test_r04_draft_generation_preserves_published_and_publish_is_idempotent(api_env):
    client, SessionLocal = api_env
    ids = seed_phase02_users(SessionLocal)
    admin_headers = _auth_header(ids["admin"], UserRole.ADMIN)
    doctor_headers = _auth_header(ids["doctor_user"], UserRole.DOCTOR)
    staff_headers = _auth_header(ids["staff"], UserRole.STAFF)

    db = SessionLocal()
    try:
        db.add(RosterRevision(month=2, year=2027, revision=3))
        db.add(
            DutyAssignment(
                doctor_id=ids["doctor_ids"][0],
                duty_date=date(2027, 2, 2),
                duty_type=DutyType.EMERGENCY_MORNING,
                shift=ShiftType.MORNING,
                source="manual",
                is_manual_override=True,
                notes="Published manual duty",
            )
        )
        db.commit()
        published_before = [
            (row.doctor_id, row.duty_date, row.duty_type.value)
            for row in db.query(DutyAssignment).order_by(DutyAssignment.id.asc()).all()
        ]
    finally:
        db.close()

    generated = client.post(
        "/api/roster/drafts/generate",
        json={"month": 2, "year": 2027, "preserve_manual_overrides": True, "seed": 42},
        headers=admin_headers,
    )
    assert generated.status_code == 201, generated.text
    payload = generated.json()
    draft_id = payload["draft"]["id"]
    assert payload["draft"]["base_revision"] == 3
    assert payload["draft"]["status"] == "draft"
    assert payload["comparison"]["is_stale"] is False
    assert payload["comparison"]["counts"]["added"] > 0
    assert payload["comparison"]["counts"]["retained"] >= 1
    assert payload["comparison"]["counts"]["vacant"] == 0
    assert len(payload["comparison"]["workload_differences"]) == 12
    retained = payload["comparison"]["retained"]
    assert any(item["doctor_id"] == ids["doctor_ids"][0] and item["duty_date"] == "2027-02-02" for item in retained)

    db = SessionLocal()
    try:
        published_after_generation = [
            (row.doctor_id, row.duty_date, row.duty_type.value)
            for row in db.query(DutyAssignment).order_by(DutyAssignment.id.asc()).all()
        ]
        revision = db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one()
        assert published_after_generation == published_before
        assert revision.revision == 3
        assert db.query(RosterVersion).count() == 0
    finally:
        db.close()

    # Non-admin roles only see published rows and cannot manage drafts.
    doctor_roster = client.get("/api/roster", params={"month": 2, "year": 2027}, headers=doctor_headers)
    assert doctor_roster.status_code == 200
    assert len(doctor_roster.json()) == 1
    assert client.get("/api/roster/drafts", params={"month": 2, "year": 2027}, headers=doctor_headers).status_code == 403
    assert client.post(f"/api/roster/drafts/{draft_id}/publish", json={"expected_draft_revision": 1, "expected_revision": 3}, headers=staff_headers).status_code == 403

    published = client.post(
        f"/api/roster/drafts/{draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 3, "approval_note": "Phase 02 synthetic approval"},
        headers=admin_headers,
    )
    assert published.status_code == 200, published.text
    publication = published.json()
    assert publication["idempotent_replay"] is False
    assert publication["version"]["revision"] == 4
    assert publication["version"]["kind"] == "publication"
    assert publication["version"]["assignment_count"] == 168
    assert publication["draft"]["status"] == "published"

    db = SessionLocal()
    try:
        published_rows = db.query(DutyAssignment).filter(
            DutyAssignment.duty_date >= date(2027, 2, 1),
            DutyAssignment.duty_date <= date(2027, 2, 28),
        ).all()
        assert len(published_rows) == 168
        assert db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one().revision == 4
        versions = db.query(RosterVersion).order_by(RosterVersion.revision.asc()).all()
        assert [(row.revision, row.kind) for row in versions] == [(3, "baseline"), (4, "publication")]
        notification_count = db.query(Notification).count()
        assert notification_count == 1
        assert db.query(AuditLog).filter(AuditLog.action == "roster.publish").count() == 1
    finally:
        db.close()

    replay = client.post(
        f"/api/roster/drafts/{draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 3},
        headers=admin_headers,
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["version"]["revision"] == 4

    db = SessionLocal()
    try:
        assert db.query(RosterVersion).count() == 2
        assert db.query(Notification).count() == notification_count
        assert db.query(AuditLog).filter(AuditLog.action == "roster.publish").count() == 1
        assert db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one().revision == 4
    finally:
        db.close()


def test_r04_blocked_draft_cannot_publish_and_reports_candidate_blockers(api_env):
    client, SessionLocal = api_env
    ids = seed_phase02_users(SessionLocal, doctor_count=1, max_monthly_duty=1)
    admin_headers = _auth_header(ids["admin"], UserRole.ADMIN)

    generated = client.post(
        "/api/roster/drafts/generate",
        json={"month": 2, "year": 2027, "preserve_manual_overrides": True, "seed": 7},
        headers=admin_headers,
    )
    assert generated.status_code == 201, generated.text
    body = generated.json()
    draft_id = body["draft"]["id"]
    assert body["draft"]["status"] == "blocked"
    assert body["comparison"]["counts"]["vacant"] > 0
    unfilled = [item for item in body["comparison"]["blocking_reasons"] if item["code"] == "UNFILLED_SLOT"]
    assert unfilled
    assert unfilled[0]["blocking_reasons"]
    reason_codes = {
        reason["code"]
        for candidate in unfilled[0]["blocking_reasons"]
        for reason in candidate["reasons"]
    }
    assert "OVERLOADED" in reason_codes or "WEEKLY_OFF" in reason_codes or "DOUBLE_DUTY" in reason_codes

    blocked = client.post(
        f"/api/roster/drafts/{draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 0},
        headers=admin_headers,
    )
    assert blocked.status_code == 409
    detail = blocked.json()["detail"]
    assert detail["code"] == "DRAFT_VALIDATION_FAILED"
    assert any(item["code"] == "UNFILLED_SLOT" for item in detail["conflicts"])

    db = SessionLocal()
    try:
        assert db.query(DutyAssignment).count() == 0
        assert db.query(RosterVersion).count() == 0
        revision_row = db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one_or_none()
        assert revision_row is None or revision_row.revision == 0
    finally:
        db.close()


def test_r04_stale_draft_and_leave_invalidation_are_rejected(api_env):
    client, SessionLocal = api_env
    ids = seed_phase02_users(SessionLocal)
    admin_headers = _auth_header(ids["admin"], UserRole.ADMIN)

    generated = client.post(
        "/api/roster/drafts/generate",
        json={"month": 2, "year": 2027, "preserve_manual_overrides": True, "seed": 99},
        headers=admin_headers,
    )
    assert generated.status_code == 201, generated.text
    draft_id = generated.json()["draft"]["id"]

    # Add approved leave for a doctor on a date the draft assigned them.
    db = SessionLocal()
    try:
        row = db.query(RosterDraftAssignment).filter(RosterDraftAssignment.draft_id == draft_id).first()
        doctor_id = row.doctor_id
        leave_date = row.duty_date
        db.add(
            LeaveRequest(
                doctor_id=doctor_id,
                leave_date=leave_date,
                leave_type=LeaveType.CASUAL,
                reason="Synthetic phase 02 leave",
                status=LeaveStatus.APPROVED,
            )
        )
        db.commit()
    finally:
        db.close()

    validated = client.post(f"/api/roster/drafts/{draft_id}/validate", headers=admin_headers)
    assert validated.status_code == 200, validated.text
    assert validated.json()["draft"]["status"] == "blocked"
    assert any(item["code"] == "ON_LEAVE" for item in validated.json()["comparison"]["blocking_reasons"])
    blocked_publish = client.post(
        f"/api/roster/drafts/{draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 0},
        headers=admin_headers,
    )
    assert blocked_publish.status_code == 409
    assert any(item["code"] == "ON_LEAVE" for item in blocked_publish.json()["detail"]["conflicts"])

    # A published edit makes the earlier draft stale.
    db = SessionLocal()
    try:
        db.query(LeaveRequest).filter(LeaveRequest.reason == "Synthetic phase 02 leave").delete()
        db.commit()
    finally:
        db.close()
    edit = client.post(
        "/api/roster/edits",
        json={
            "operation": "assign",
            "month": 2,
            "year": 2027,
            "expected_revision": 0,
            "doctor_id": ids["doctor_ids"][1],
            "duty_date": "2027-02-01",
            "duty_type": "Emergency Morning",
        },
        headers=admin_headers,
    )
    assert edit.status_code == 200, edit.text
    stale_validate = client.post(f"/api/roster/drafts/{draft_id}/validate", headers=admin_headers)
    assert stale_validate.status_code == 200
    assert stale_validate.json()["draft"]["status"] == "blocked"
    assert any(item["code"] == "STALE_DRAFT" for item in stale_validate.json()["comparison"]["blocking_reasons"])
    stale_publish = client.post(
        f"/api/roster/drafts/{draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 1},
        headers=admin_headers,
    )
    assert stale_publish.status_code == 409
    assert stale_publish.json()["detail"]["code"] == "STALE_DRAFT"


def test_r04_history_rollback_and_draft_edit(api_env):
    client, SessionLocal = api_env
    ids = seed_phase02_users(SessionLocal)
    admin_headers = _auth_header(ids["admin"], UserRole.ADMIN)

    first = client.post(
        "/api/roster/drafts/generate",
        json={"month": 2, "year": 2027, "preserve_manual_overrides": True, "seed": 11},
        headers=admin_headers,
    )
    assert first.status_code == 201, first.text
    first_draft_id = first.json()["draft"]["id"]
    first_publish = client.post(
        f"/api/roster/drafts/{first_draft_id}/publish",
        json={"expected_draft_revision": 1, "expected_revision": 0},
        headers=admin_headers,
    )
    assert first_publish.status_code == 200, first_publish.text
    first_version = first_publish.json()["version"]
    first_snapshot = client.get(f"/api/roster/versions/{first_version['id']}", headers=admin_headers).json()["assignments"]

    second = client.post(
        "/api/roster/drafts/generate",
        json={"month": 2, "year": 2027, "preserve_manual_overrides": True, "seed": 22},
        headers=admin_headers,
    )
    assert second.status_code == 201, second.text
    second_draft = second.json()
    second_draft_id = second_draft["draft"]["id"]
    draft_rows = second_draft["assignments"]
    source = next(row for row in draft_rows if row["duty_date"] == "2027-02-01")
    assigned_that_day = {row["doctor_id"] for row in draft_rows if row["duty_date"] == "2027-02-01"}
    replacement_id = next(
        doctor_id
        for doctor_id in ids["doctor_ids"][1:]
        if doctor_id != source["doctor_id"] and doctor_id not in assigned_that_day
    )
    # Remove and re-add is a valid way to exercise conflict resolution on a draft.
    removed = client.post(
        f"/api/roster/drafts/{second_draft_id}/edits",
        json={
            "operation": "remove",
            "expected_draft_revision": second_draft["draft"]["draft_revision"],
            "source_draft_assignment_id": source["id"],
        },
        headers=admin_headers,
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["changed"] is True
    assert removed.json()["comparison"]["counts"]["vacant"] == 1
    re_added = client.post(
        f"/api/roster/drafts/{second_draft_id}/edits",
        json={
            "operation": "assign",
            "expected_draft_revision": removed.json()["draft"]["draft_revision"],
            "doctor_id": replacement_id,
            "duty_date": source["duty_date"],
            "duty_type": source["duty_type"],
        },
        headers=admin_headers,
    )
    assert re_added.status_code == 200, re_added.text
    assert re_added.json()["comparison"]["counts"]["vacant"] == 0

    # Another reviewer still has the pre-edit confirmation open.
    def publication_state():
        with SessionLocal() as db:
            return (
                db.query(RosterRevision.revision).filter_by(month=2, year=2027).scalar(),
                db.query(DutyAssignment.id, DutyAssignment.doctor_id).order_by(DutyAssignment.id).all(),
                db.query(RosterVersion).count(),
                db.query(Notification).count(),
                db.query(AuditLog).count(),
            )

    before = publication_state()
    path = f"/api/roster/drafts/{second_draft_id}/publish"
    assert client.post(path, json={"expected_revision": 1}, headers=admin_headers).status_code == 422
    stale = client.post(
        path,
        json={"expected_revision": 1, "expected_draft_revision": second_draft["draft"]["draft_revision"]},
        headers=admin_headers,
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "STALE_DRAFT_REVISION"
    assert stale.json()["detail"]["draft_revision"] == re_added.json()["draft"]["draft_revision"]
    assert publication_state() == before

    second_publish = client.post(
        f"/api/roster/drafts/{second_draft_id}/publish",
        json={"expected_draft_revision": re_added.json()["draft"]["draft_revision"], "expected_revision": 1},
        headers=admin_headers,
    )
    assert second_publish.status_code == 200, second_publish.text
    assert second_publish.json()["version"]["revision"] == 2

    history = client.get("/api/roster/versions", params={"month": 2, "year": 2027}, headers=admin_headers)
    assert history.status_code == 200
    history_rows = history.json()
    assert [row["revision"] for row in history_rows] == [2, 1]
    assert history_rows[0]["is_current"] is True

    rollback = client.post(
        f"/api/roster/versions/{first_version['id']}/rollback",
        json={"expected_revision": 2, "reason": "Restore reviewed February plan"},
        headers=admin_headers,
    )
    assert rollback.status_code == 200, rollback.text
    restored = rollback.json()
    assert restored["version"]["revision"] == 3
    assert restored["version"]["kind"] == "rollback"
    assert restored["version"]["rollback_of_version_id"] == first_version["id"]
    assert restored["version"]["is_current"] is True

    history_after = client.get("/api/roster/versions", params={"month": 2, "year": 2027}, headers=admin_headers).json()
    assert [row["revision"] for row in history_after] == [3, 2, 1]
    assert history_after[0]["is_current"] is True

    current_rows = client.get("/api/roster", params={"month": 2, "year": 2027}, headers=admin_headers).json()
    current_snapshot = sorted(
        (row["doctor_id"], row["duty_date"], row["duty_type"], row["shift"])
        for row in current_rows
    )
    expected_snapshot = sorted(
        (row["doctor_id"], row["duty_date"], row["duty_type"], row["shift"])
        for row in first_snapshot
    )
    assert current_snapshot == expected_snapshot

    db = SessionLocal()
    try:
        assert db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one().revision == 3
        assert db.query(AuditLog).filter(AuditLog.action == "roster.rollback").count() == 1
        assert db.query(RosterVersion).filter(RosterVersion.kind == "rollback").count() == 1
        assert db.query(Notification).count() >= 2
    finally:
        db.close()


def test_r04_concurrent_publication_is_serialized_on_postgres(postgres_app_env, monkeypatch):
    app, SessionLocal = postgres_app_env
    ids = seed_phase02_users(SessionLocal)
    headers = _auth_header(ids["admin"], UserRole.ADMIN)

    with TestClient(app) as client:
        first = client.post(
            "/api/roster/drafts/generate",
            json={"month": 2, "year": 2027, "seed": 101},
            headers=headers,
        )
        second = client.post(
            "/api/roster/drafts/generate",
            json={"month": 2, "year": 2027, "seed": 202},
            headers=headers,
        )
    assert first.status_code == 201 and second.status_code == 201
    draft_ids = [first.json()["draft"]["id"], second.json()["draft"]["id"]]

    barrier = Barrier(2)
    thread_state = local()
    original_lock = RosterScheduler._lock_revision_rows

    def synchronized_lock(self, periods):
        if not getattr(thread_state, "waited", False):
            thread_state.waited = True
            barrier.wait(timeout=15)
        return original_lock(self, periods)

    monkeypatch.setattr(RosterScheduler, "_lock_revision_rows", synchronized_lock)

    def publish(index: int):
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post(
                f"/api/roster/drafts/{draft_ids[index]}/publish",
                json={"expected_draft_revision": 1, "expected_revision": 0},
                headers=headers,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(publish, [0, 1]))

    assert sorted(response.status_code for response in responses) == [200, 409]
    success = next(response for response in responses if response.status_code == 200)
    conflict = next(response for response in responses if response.status_code == 409)
    assert success.json()["version"]["revision"] == 1
    assert conflict.json()["detail"]["code"] == "STALE_DRAFT"

    db = SessionLocal()
    try:
        assert db.query(RosterVersion).filter(RosterVersion.month == 2, RosterVersion.year == 2027).count() == 1
        assert db.query(RosterRevision).filter(RosterRevision.month == 2, RosterRevision.year == 2027).one().revision == 1
        assert db.query(DutyAssignment).filter(
            DutyAssignment.duty_date >= date(2027, 2, 1),
            DutyAssignment.duty_date <= date(2027, 2, 28),
        ).count() == 168
        assert db.query(AuditLog).filter(AuditLog.action == "roster.publish").count() == 1
        assert db.query(Notification).count() == 1
        published_draft_id = db.query(RosterVersion).one().draft_id
        assert published_draft_id in draft_ids
    finally:
        db.close()
