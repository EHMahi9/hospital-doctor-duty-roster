from datetime import timedelta

import pytest

from app.api.routes.workforce import today
from app.core.security import create_access_token
from app.models import Department, Doctor, DutyAssignment, User
from app.models.enums import DutyType, PreferredShift, ShiftType, UserRole


def seed_workforce(db, password_hash):
    team = Department(name="Test service", code="QAT")
    db.add(team)
    db.flush()
    headers = {}
    day = today() + timedelta(days=1)
    duties = []
    for index, name in enumerate(["Ada", "Ben", "Cora", "Manager", "Clerk"]):
        role = [UserRole.DOCTOR] * 3 + [UserRole.ADMIN, UserRole.STAFF]
        user = User(
            full_name=name,
            email=f"{name.lower()}@workforce.example.com",
            role=role[index],
            hashed_password=password_hash,
        )
        db.add(user)
        db.flush()
        headers[name] = {"Authorization": "Bearer " + create_access_token(user.id, {"role": user.role.value})}
        if index >= 3:
            continue
        doctor = Doctor(
            name=name,
            user_id=user.id,
            email=user.email,
            department_id=team.id,
            phone="00000000000",
            designation="Doctor",
            preferred_shift=PreferredShift.FLEXIBLE,
            max_monthly_duty=25,
            weekly_off_day=(day + timedelta(days=4)).strftime("%A"),
        )
        db.add(doctor)
        db.flush()
        if index < 2:
            row = DutyAssignment(
                doctor_id=doctor.id,
                duty_date=day + timedelta(days=index),
                duty_type=DutyType.EMERGENCY_MORNING,
                shift=ShiftType.MORNING,
            )
            db.add(row)
            db.flush()
            duties.append(row.id)
    db.commit()
    return headers, duties, day


@pytest.fixture
def team(api_env):
    client, sessions = api_env
    with sessions() as db:
        headers, ids, day = seed_workforce(db, "unused")

    def call(who, url, data=None, method=None):
        return client.request(
            method or ("POST" if data else "GET"), "/api/" + url, headers=headers[who], json=data
        )

    return call, ids, day


def test_consent_and_visibility(team):
    call, ids, day = team
    assert call("Clerk", "workforce/swaps").status_code == 403
    assert call("Manager", "workforce/schedule").status_code == 403
    assert len(call("Ada", "workforce/schedule").json()["week"]) == 1
    options = call("Ada", f"workforce/options?source_id={ids[0]}&day={day + timedelta(days=1)}").json()
    assert [s["id"] for s in options] == ids[1:]
    path = "workforce/swaps"
    offer = dict(source_id=ids[0], target_id=ids[1])
    assert call("Cora", path, offer).status_code == 403
    proposed = call("Ada", path, offer)
    assert proposed.status_code == 201, proposed.text
    assert call("Ada", path, offer).status_code == 409
    assert call("Cora", path).json() == []
    url = f"{path}/{proposed.json()['id']}"

    def decide(who, action):
        return call(who, url, {"action": action}, "PATCH")

    assert decide("Manager", "approve").status_code == 409
    assert decide("Ada", "accept").status_code == 403
    assert decide("Ben", "accept").status_code == 200
    assert decide("Ben", "approve").status_code == 403
    assert decide("Manager", "approve").json()["status"] == "approved"
    assert decide("Manager", "approve").status_code == 409
    assert call("Ben", "workforce/schedule").json()["upcoming"]["date"] == str(day)
    alert = call("Ada", "notifications?unread=true").json()[0]
    read = f"notifications/{alert['id']}/read"
    assert call("Cora", read, method="PATCH").status_code == 404
    assert call("Ada", read, method="PATCH").json()["read_at"]
    assert alert["id"] not in [n["id"] for n in call("Ada", "notifications?unread=true").json()]


def test_leave_coverage_and_expiry(team):
    call, ids, day = team
    call("Ada", "workforce/swaps", dict(source_id=ids[0], target_id=ids[1]))
    me = call("Ada", "workforce/schedule").json()["doctor_id"]
    body = dict(doctor_id=me, leave_date=str(day), reason="Time away")
    assert call("Ben", "leaves", body).status_code == 403
    request = call("Ada", "leaves", body).json()
    assert call("Ada", "leaves", body).status_code == 409
    path = f"leaves/{request['id']}/cancel"
    assert call("Ben", path, method="PATCH").status_code == 404
    assert call("Ada", path, method="PATCH").json()["status"] == "cancelled"
    path = f"leaves/{call('Ada', 'leaves', body).json()['id']}"
    assert call("Ben", path + "/coverage").status_code == 403
    coverage = call("Manager", path + "/coverage").json()
    decision = dict(
        status="approved",
        assignment_id=ids[0],
        expected_revision=55,
        replacement_id=coverage["candidates"][0]["doctor_id"],
    )
    assert call("Manager", path + "/decision", decision, "PATCH").status_code == 409
    assert call("Ada", "workforce/schedule").json()["upcoming"]["id"] == ids[0]
    decision["expected_revision"] = coverage["expected_revision"]
    approved = call("Manager", path + "/decision", decision, "PATCH")
    assert approved.status_code == 200, approved.text
    assert call("Ada", "workforce/schedule").json()["upcoming"] is None
    assert call("Ada", "workforce/swaps").json()[0]["status"] == "expired"


def test_decisions_and_revalidation(team):
    call, ids, day = team
    path = "workforce/swaps"

    def propose():
        response = call("Ada", path, {"source_id": ids[0], "target_id": ids[1]})
        assert response.status_code == 201
        return f"{path}/{response.json()['id']}"

    url = propose()
    assert call("Ben", url, {"action": "decline"}, "PATCH").json()["status"] == "declined"
    url = propose()
    assert call("Ada", url, {"action": "cancel"}, "PATCH").json()["status"] == "cancelled"
    assert call("Ben", url, {"action": "accept"}, "PATCH").status_code == 409
    url = propose()
    assert call("Ben", url, {"action": "accept"}, "PATCH").status_code == 200
    leave = call("Ben", "leaves", {
        "doctor_id": call("Ben", "workforce/schedule").json()["doctor_id"],
        "leave_date": str(day),
        "reason": "Unavailable",
    }).json()
    assert call("Manager", f"leaves/{leave['id']}/decision", {"status": "approved"}, "PATCH").status_code == 200
    assert call("Manager", url, {"action": "approve"}, "PATCH").status_code == 409
    assert call("Ada", "workforce/schedule").json()["upcoming"]["id"] == ids[0]
    assert call("Manager", url, {"action": "reject"}, "PATCH").json()["status"] == "rejected"


def test_postgres_simultaneous_swap_approval(postgres_app_env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient

    from app.models import AuditLog, RosterRevision

    app, sessions = postgres_app_env
    with sessions() as db:
        headers, ids, _ = seed_workforce(db, "unused")
    with TestClient(app) as client:
        pending = client.post(
            "/api/workforce/swaps",
            json={"source_id": ids[0], "target_id": ids[1]},
            headers=headers["Ada"],
        )
        assert pending.status_code == 201
        path = f"/api/workforce/swaps/{pending.json()['id']}"
        assert client.patch(path, json={"action": "accept"}, headers=headers["Ben"]).status_code == 200

    barrier = Barrier(2, timeout=15)

    def approve():
        with TestClient(app) as client:
            barrier.wait()
            return client.patch(path, json={"action": "approve"}, headers=headers["Manager"]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(approve) for _ in range(2)]
        assert sorted(result.result() for result in results) == [200, 409]

    with sessions() as db:
        assert db.query(DutyAssignment).count() == 2
        assert db.query(AuditLog).filter_by(action="swap.approved").count() == 1
        assert db.query(AuditLog).filter_by(action="roster.swap").count() == 1
        assert [row.revision for row in db.query(RosterRevision)] in ([1], [1, 1])
