from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.models import ClinicSession, Department


def _seed(sessions):
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    with sessions() as db:
        department = Department(name="Synthetic Public Cardiology", code="SYN-PUB-CARD")
        db.add(department)
        db.flush()
        rows = []
        for index, status in enumerate(("published", "draft", "cancelled", "cancelled", "cancelled")):
            row = ClinicSession(
                department_id=department.id,
                display_title=f"Synthetic public clinic {index}",
                starts_at=start + timedelta(hours=index),
                ends_at=start + timedelta(hours=index + 2),
                timezone="Asia/Dhaka",
                location_name="Synthetic Public Building, Room 2",
                status=status,
                public_note=("Synthetic closure notice" if status == "cancelled" else "Synthetic public information"),
                published_at=(start - timedelta(days=1) if status == "cancelled" and index in {2, 4} else None),
            )
            db.add(row)
            rows.append(row)
        db.commit()
        return start


def test_public_schedule_is_disabled_by_default_and_has_strict_projection(api_env, monkeypatch):
    client, sessions = api_env
    start = _seed(sessions)
    monkeypatch.setattr(settings, "enable_public_clinic_schedule", False)

    disabled = client.get("/api/public/clinic-sessions")
    assert disabled.status_code == 503

    monkeypatch.setattr(settings, "enable_public_clinic_schedule", True)
    response = client.get(
        "/api/public/clinic-sessions",
        params={
            "starts_after": (start - timedelta(hours=1)).isoformat(),
            "starts_before": (start + timedelta(days=1)).isoformat(),
            "q": "public building",
            "limit": 1,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["schema_version"] == "1"
    assert len(payload["sessions"]) == 1
    assert payload["sessions"][0]["status"] == "published"
    assert set(payload["sessions"][0]) == {
        "title", "starts_at", "ends_at", "timezone", "location", "status", "public_note"
    }
    assert "doctor_id" not in payload["sessions"][0]
    assert "department_id" not in payload["sessions"][0]
    assert payload["next_offset"] is None
    assert len(payload["cancellations"]) == 1
    assert payload["cancellations"][0]["public_notice"] == "Synthetic closure notice"
    assert payload["cancellations"][0]["status"] == "cancelled"
    assert payload["cancellations_next_offset"] == 1

    more_cancellations = client.get(
        "/api/public/clinic-sessions",
        params={
            "starts_after": (start - timedelta(hours=1)).isoformat(),
            "starts_before": (start + timedelta(days=1)).isoformat(),
            "q": "public building",
            "limit": 1,
            "cancellation_offset": 1,
        },
    )
    assert more_cancellations.status_code == 200
    assert len(more_cancellations.json()["cancellations"]) == 1
    assert more_cancellations.json()["cancellations_next_offset"] is None

    unrelated_search = client.get(
        "/api/public/clinic-sessions",
        params={
            "starts_after": (start - timedelta(hours=1)).isoformat(),
            "starts_before": (start + timedelta(days=1)).isoformat(),
            "q": "neurology only",
        },
    )
    assert unrelated_search.status_code == 200
    assert unrelated_search.json()["sessions"] == []
    assert unrelated_search.json()["cancellations"] == []


def test_public_range_is_bounded_and_search_does_not_match_unpublished(api_env, monkeypatch):
    client, sessions = api_env
    _seed(sessions)
    monkeypatch.setattr(settings, "enable_public_clinic_schedule", True)

    too_wide = client.get(
        "/api/public/clinic-sessions",
        params={
            "starts_after": "2027-01-01T00:00:00+00:00",
            "starts_before": "2027-02-02T00:00:00+00:00",
        },
    )
    assert too_wide.status_code == 422

    naive = client.get(
        "/api/public/clinic-sessions",
        params={"starts_after": "2027-01-01T00:00:00", "starts_before": "2027-01-02T00:00:00+00:00"},
    )
    assert naive.status_code == 422

    blank_search = client.get("/api/public/clinic-sessions", params={"q": "   "})
    assert blank_search.status_code == 422

    # All configured test sessions are outside this explicit range.
    empty = client.get(
        "/api/public/clinic-sessions",
        params={
            "starts_after": "2020-01-01T00:00:00+00:00",
            "starts_before": "2020-01-02T00:00:00+00:00",
        },
    )
    assert empty.status_code == 200
    assert empty.json()["sessions"] == []
