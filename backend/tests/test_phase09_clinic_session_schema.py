from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import ClinicSession, ClinicSessionEvent, Department


def _department(db_session):
    department = Department(name="Synthetic Cardiology", code="SYN-CARD")
    db_session.add(department)
    db_session.flush()
    return department


def _session(department_id, **overrides):
    values = {
        "department_id": department_id,
        "display_title": "Synthetic outpatient clinic",
        "starts_at": datetime(2027, 1, 4, 3, tzinfo=timezone.utc),
        "ends_at": datetime(2027, 1, 4, 7, tzinfo=timezone.utc),
        "timezone": "Asia/Dhaka",
        "location_name": "Synthetic Building, Room 3",
        "status": "draft",
    }
    values.update(overrides)
    return ClinicSession(**values)


def test_clinic_session_is_independent_and_has_revisioned_event_history(db_session):
    department = _department(db_session)
    session = _session(department.id)
    db_session.add(session)
    db_session.flush()

    event = ClinicSessionEvent(
        clinic_session_id=session.id,
        action="created",
        revision=session.revision,
        after_json={"status": "draft", "title": "Synthetic outpatient clinic"},
    )
    db_session.add(event)
    db_session.commit()

    saved = db_session.query(ClinicSession).one()
    assert saved.status == "draft"
    assert saved.revision == 1
    assert saved.doctor_id is None
    assert saved.events[0].action == "created"
    assert saved.events[0].after_json["status"] == "draft"
    assert not hasattr(saved, "duty_assignment_id")


def test_clinic_session_rejects_end_at_or_before_start(db_session):
    department = _department(db_session)
    db_session.add(_session(department.id, ends_at=datetime(2027, 1, 4, 3, tzinfo=timezone.utc)))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_clinic_session_rejects_unknown_status(db_session):
    department = _department(db_session)
    db_session.add(_session(department.id, status="public"))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
