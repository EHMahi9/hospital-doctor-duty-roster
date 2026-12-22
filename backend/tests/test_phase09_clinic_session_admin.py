from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.models import AuditLog, ClinicSession, ClinicSessionEvent, Department, Doctor, User
from app.models.enums import PreferredShift, UserRole


def _seed(api_env):
    client, sessions = api_env
    with sessions() as db:
        department = Department(name="Synthetic Admin Cardiology", code="SYN-ADM-CARD")
        other_department = Department(name="Synthetic Admin Neurology", code="SYN-ADM-NEURO")
        db.add_all([department, other_department])
        db.flush()
        accounts = {}
        for name, role in (("admin", UserRole.ADMIN), ("super", UserRole.SUPER_ADMIN),
                           ("staff", UserRole.STAFF), ("doctor", UserRole.DOCTOR)):
            user = User(
                full_name=f"Synthetic {name.title()}",
                email=f"{name}@clinic-session-test.example",
                hashed_password="not-used-by-token-test",
                role=role,
            )
            db.add(user)
            db.flush()
            accounts[name] = {"Authorization": f"Bearer {create_access_token(user.id)}"}
        doctor = Doctor(
            name="Synthetic Doctor",
            email="doctor-profile@clinic-session-test.example",
            phone="00000000000",
            department_id=department.id,
            designation="Synthetic Specialist",
            preferred_shift=PreferredShift.FLEXIBLE,
        )
        db.add(doctor)
        db.commit()
        return accounts, department.id, other_department.id, doctor.id, sessions


def _payload(department_id, **overrides):
    payload = {
        "department_id": department_id,
        "display_title": "Synthetic outpatient clinic",
        "starts_at": "2027-01-04T09:00:00+06:00",
        "ends_at": "2027-01-04T13:00:00+06:00",
        "timezone": "Asia/Dhaka",
        "location_name": "Synthetic Building, Room 3",
    }
    payload.update(overrides)
    return payload


def _request(client, headers, method, path, body=None):
    return client.request(method, f"/api/clinic-sessions{path}", headers=headers, json=body)


def test_admin_only_crud_preview_publish_cancel_and_audit(api_env):
    client, _ = api_env
    accounts, department_id, _, doctor_id, sessions = _seed(api_env)

    denied = _request(client, accounts["staff"], "POST", "/admin", _payload(department_id))
    assert denied.status_code == 403
    denied_doctor = _request(client, accounts["doctor"], "GET", "/admin")
    assert denied_doctor.status_code == 403
    assert _request(client, accounts["admin"], "GET", "").status_code == 404

    created = _request(
        client, accounts["admin"], "POST", "/admin", _payload(department_id, doctor_id=doctor_id)
    )
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["status"] == "draft"
    assert session["revision"] == 1
    assert session["doctor_id"] == doctor_id
    session_id = session["id"]

    preview = _request(client, accounts["admin"], "POST", f"/admin/{session_id}/preview")
    assert preview.status_code == 200
    assert set(preview.json()) == {
        "id", "department_id", "doctor_id", "title", "starts_at", "ends_at",
        "timezone", "location", "status", "public_note",
    }
    assert "created_by_id" not in preview.json()

    edited = _request(
        client,
        accounts["admin"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 1, "public_note": "Synthetic note", "change_reason": "Approved copy update"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["revision"] == 2
    assert edited.json()["public_note"] == "Synthetic note"

    stale = _request(
        client,
        accounts["super"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 1, "display_title": "Stale edit"},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["current_revision"] == 2

    draft_edit = _request(
        client,
        accounts["admin"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 2, "display_title": "Updated draft title"},
    )
    assert draft_edit.status_code == 200
    assert draft_edit.json()["revision"] == 3

    no_confirm = _request(
        client,
        accounts["admin"],
        "POST",
        f"/admin/{session_id}/publish",
        {"expected_revision": 3},
    )
    assert no_confirm.status_code == 422
    published = _request(
        client,
        accounts["admin"],
        "POST",
        f"/admin/{session_id}/publish",
        {"expected_revision": 3, "confirm": True},
    )
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    assert published.json()["revision"] == 4

    published_edit_without_reason = _request(
        client,
        accounts["admin"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 4, "display_title": "Published edit"},
    )
    assert published_edit_without_reason.status_code == 422

    updated_published = _request(
        client,
        accounts["admin"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 4, "public_note": "Updated synthetic note", "change_reason": "Correction"},
    )
    assert updated_published.status_code == 200
    assert updated_published.json()["revision"] == 5

    cancelled = _request(
        client,
        accounts["super"],
        "POST",
        f"/admin/{session_id}/cancel",
        {"expected_revision": 5, "confirm": True, "public_notice": "Synthetic closure notice"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["revision"] == 6
    assert cancelled.json()["public_note"] == "Synthetic closure notice"

    events = _request(client, accounts["admin"], "GET", f"/admin/{session_id}/events")
    assert events.status_code == 200
    assert [event["action"] for event in events.json()] == [
        "created", "updated", "updated", "published", "updated", "cancelled"
    ]
    assert events.json()[1]["change_reason"] == "Approved copy update"

    with sessions() as db:
        assert db.query(ClinicSessionEvent).filter_by(clinic_session_id=session_id).count() == 6


def test_session_validation_and_revision_conflict_are_safe(api_env):
    client, _ = api_env
    accounts, department_id, other_department_id, doctor_id, sessions = _seed(api_env)

    invalid_timezone = _request(
        client,
        accounts["admin"],
        "POST",
        "/admin",
        _payload(department_id, timezone="Mars/Olympus"),
    )
    assert invalid_timezone.status_code == 422

    naive_time = _request(
        client,
        accounts["admin"],
        "POST",
        "/admin",
        _payload(department_id, starts_at="2027-01-04T09:00:00"),
    )
    assert naive_time.status_code == 422

    mismatch = _request(
        client,
        accounts["admin"],
        "POST",
        "/admin",
        _payload(other_department_id, doctor_id=doctor_id),
    )
    assert mismatch.status_code == 422

    created = _request(client, accounts["super"], "POST", "/admin", _payload(department_id))
    session_id = created.json()["id"]
    update = _request(
        client,
        accounts["admin"],
        "PATCH",
        f"/admin/{session_id}",
        {"expected_revision": 1, "ends_at": "2027-01-04T08:00:00+06:00"},
    )
    assert update.status_code == 422

    assert _request(client, accounts["admin"], "GET", "/admin?limit=101").status_code == 422
    listing = _request(client, accounts["admin"], "GET", "/admin?status=draft&limit=10")
    assert listing.status_code == 200
    assert all(item["status"] == "draft" for item in listing.json())



def test_concurrent_session_updates_only_commit_one_revision(postgres_app_env):
    app, sessions = postgres_app_env
    with sessions() as db:
        department = Department(name="Synthetic Concurrent Cardiology", code="SYN-CON-CARD")
        admin = User(
            full_name="Synthetic Concurrent Admin",
            email="concurrent-admin@clinic-session-test.example",
            hashed_password="not-used-by-token-test",
            role=UserRole.ADMIN,
        )
        db.add_all([department, admin])
        db.flush()
        session = ClinicSession(
            department_id=department.id,
            display_title="Synthetic concurrent clinic",
            starts_at=datetime(2027, 1, 4, 3, tzinfo=timezone.utc),
            ends_at=datetime(2027, 1, 4, 7, tzinfo=timezone.utc),
            timezone="Asia/Dhaka",
            location_name="Synthetic Building",
            status="draft",
            created_by_id=admin.id,
            updated_by_id=admin.id,
        )
        db.add(session)
        db.flush()
        db.add(ClinicSessionEvent(
            clinic_session_id=session.id,
            actor_id=admin.id,
            action="created",
            revision=1,
            after_json={"status": "draft", "revision": 1},
        ))
        session_id = session.id
        token = create_access_token(admin.id)
        db.commit()

    start = Barrier(2)

    def update(note):
        start.wait(timeout=10)
        with TestClient(app) as client:
            return client.patch(
                f"/api/clinic-sessions/admin/{session_id}",
                headers={"Authorization": f"Bearer {token}"},
                json={"expected_revision": 1, "public_note": note},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(update, ("Synthetic update A", "Synthetic update B")))

    assert sorted(response.status_code for response in responses) == [200, 409]
    stale = next(response for response in responses if response.status_code == 409)
    assert stale.json()["detail"]["current_revision"] == 2
    with sessions() as db:
        current = db.query(ClinicSession).filter_by(id=session_id).one()
        assert current.revision == 2
        assert current.public_note in {"Synthetic update A", "Synthetic update B"}
        assert db.query(ClinicSessionEvent).filter_by(clinic_session_id=session_id).count() == 2
        assert db.query(AuditLog).filter_by(entity_type="ClinicSession", action="clinic_session.updated").count() == 1
